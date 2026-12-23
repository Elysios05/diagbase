"""Entry point used by the pipeline: PDF or Word -> text (OCR fallback) -> type -> provider."""

from __future__ import annotations

import contextlib
import json
import logging
from dataclasses import asdict, dataclass
from pathlib import Path

from diagbase.config import Settings
from diagbase.extraction.champs import StructureError, loads_tolerant
from diagbase.extraction.detection import detect_code, type_member
from diagbase.extraction.double_lecture import DoubleLecture, double_read, enabled
from diagbase.extraction.localisation import Zone, localiser
from diagbase.extraction.pdftext import PdfText, extract_text, scan_reading
from diagbase.extraction.providers import get_provider
from diagbase.extraction.wordtext import extract_docx_text, is_docx, is_legacy_doc

log = logging.getLogger(__name__)


@dataclass
class ExtractionOutcome:
    texte: str
    ocr_utilise: bool
    type_detecte: str | None
    sortie_brute: str
    tokens_entree: int = 0
    tokens_sortie: int = 0
    cout_estime: float = 0.0
    # Where each value is written (issue #103), for ``Rapport.positions``; None for a Word
    # document or an unreadable output.
    positions: dict[str, list[Zone]] | None = None
    # AI calls made (1, plus 1 with the double reading of the critical fields, issue #217);
    # the tokens and cost above include the second reading.
    appels_ia: int = 1
    double_lecture: DoubleLecture | None = None


def estimate_cost(settings: Settings, tokens_in: int, tokens_out: int) -> float:
    return (
        tokens_in * settings.ai_price_input_per_mtok
        + tokens_out * settings.ai_price_output_per_mtok
    ) / 1_000_000


def read_document(path: Path, settings: Settings) -> PdfText:
    """Text of a deposited document. The format is told by the content, not the file name
    (stored files may all carry the same suffix): Word (.docx), else PDF."""
    if is_docx(path) or is_legacy_doc(path):
        return extract_docx_text(path)
    return extract_text(path, settings.ocr_enabled, settings.ocr_lang)


def cached_text(pdf_path: Path, settings: Settings) -> PdfText:
    """Text extraction (and OCR) is deterministic: retries re-use it, only the AI is re-run."""
    mode = f"ocr-{settings.ocr_lang}" if settings.ocr_enabled else "sans-ocr"
    if settings.ocr_enabled and scan_reading() != "tesseract":
        mode += f"-{scan_reading()}"  # another reading of the scans, another cache
    cache = pdf_path.with_name(f"{pdf_path.name}.texte.{mode}.json")
    if cache.exists() and cache.stat().st_mtime >= pdf_path.stat().st_mtime:
        try:
            cached = PdfText(**json.loads(cache.read_text(encoding="utf-8")))
        except (ValueError, TypeError):
            pass
        else:
            # Caches written before the word boxes were kept are read again (once).
            if cached.pages is not None or is_docx(pdf_path) or is_legacy_doc(pdf_path):
                return cached
    pdf = read_document(pdf_path, settings)
    if pdf.texte:
        with contextlib.suppress(OSError):  # read-only storage: no cache, still correct
            cache.write_text(json.dumps(asdict(pdf), ensure_ascii=False), encoding="utf-8")
    return pdf


def _provider_type(code: str) -> str:
    """What the provider receives: the member of the real estate enumeration for a real
    estate type (fake providers of the tests read ``.value``), the code itself for a type of
    another domain (issue #190)."""
    try:
        return type_member(code)
    except ValueError:
        return code


def run_extraction(
    pdf_path: Path,
    settings: Settings,
    tentative: int = 0,
    type_force: str | None = None,
    domaine: str | None = None,
) -> ExtractionOutcome:
    """Extract text (OCR fallback), detect the type, route to the type's prompt + schema.

    ``type_force`` (a type code, set when a person reclassified the report) skips the
    detection: that type's prompt, schema and rules are used and an alert says it was forced.
    An unknown code is treated like an unrecognised type (nothing guessed). ``domaine`` (a
    domain code, chosen at deposit) limits the detection to that domain's types."""
    from diagbase.domaines import all_types

    pdf = cached_text(pdf_path, settings)
    forced_alert: list[str] = []
    code: str | None
    if type_force is None:
        code = detect_code(pdf.texte, domaine)
    elif type_force in all_types():
        code = type_force
        forced_alert = [f"type de diagnostic forcé par une personne : {code}"]
    else:
        code = None
    if code is None:
        # No type: an explicit, schema-invalid answer -> handled as a structure error.
        raw = json.dumps(
            {"type_diagnostic": None, "alertes": ["type de diagnostic non reconnu", *pdf.alertes]},
            ensure_ascii=False,
        )
        return ExtractionOutcome(pdf.texte, pdf.ocr_utilise, None, raw)
    provider = get_provider(settings, ocr=pdf.ocr_utilise)
    out = provider.extract(pdf.texte, _provider_type(code), tentative)
    # The mock rebuilds its own OCR alerts; a Word document's alerts (checkbox, revisions)
    # exist only here, so they are passed on whatever the provider.
    pass_pdf_alerts = bool(pdf.alertes) and (provider.name == "litellm" or is_docx(pdf_path))
    if forced_alert or pass_pdf_alerts:
        extra = [*forced_alert, *(pdf.alertes if pass_pdf_alerts else [])]
        try:
            payload = json.loads(out.sortie_brute)
            payload.setdefault("alertes", []).extend(extra)
            out.sortie_brute = json.dumps(payload, ensure_ascii=False)
        except (json.JSONDecodeError, AttributeError):
            pass  # left to the tolerant parser / structure retry
    if not enabled(settings):
        return ExtractionOutcome(
            positions=locate(pdf, out.sortie_brute),
            texte=pdf.texte,
            ocr_utilise=pdf.ocr_utilise,
            type_detecte=code,
            sortie_brute=out.sortie_brute,
            tokens_entree=out.tokens_entree,
            tokens_sortie=out.tokens_sortie,
            cout_estime=estimate_cost(settings, out.tokens_entree, out.tokens_sortie),
        )
    # Double reading of the critical fields (issue #217): a disagreement empties the field
    # and raises an alert that sends it to review, with both readings and where they are.
    dl = double_read(pdf, code, out.sortie_brute, settings)
    positions = locate(pdf, dl.sortie_brute)
    if positions is not None:
        positions.update(dl.positions)
    tokens_in = out.tokens_entree + dl.tokens_entree
    tokens_out = out.tokens_sortie + dl.tokens_sortie
    return ExtractionOutcome(
        positions=positions,
        texte=pdf.texte,
        ocr_utilise=pdf.ocr_utilise,
        type_detecte=code,
        sortie_brute=dl.sortie_brute,
        tokens_entree=tokens_in,
        tokens_sortie=tokens_out,
        cout_estime=estimate_cost(settings, tokens_in, tokens_out),
        appels_ia=1 + dl.appels,
        double_lecture=dl,
    )


def locate(pdf: PdfText, sortie_brute: str) -> dict[str, list[Zone]] | None:
    """Zones of the values of an AI answer in the document. Never fails the extraction: an
    unreadable answer or an unexpected error gives no positions (logged)."""
    if pdf.pages is None:
        return None
    try:
        payload = loads_tolerant(sortie_brute)
    except StructureError:
        return None
    if not isinstance(payload, dict):
        return None
    try:
        return localiser(pdf.pages, payload)
    except Exception:  # the highlight is a help for the review, never a blocker
        log.exception("localisation of the extracted values failed")
        return None
