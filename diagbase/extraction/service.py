"""Entry point used by the pipeline: PDF -> text (OCR fallback) -> type -> provider."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from diagbase.config import Settings
from diagbase.extraction.detection import detect_type
from diagbase.extraction.pdftext import extract_text
from diagbase.extraction.providers import get_provider


@dataclass
class ExtractionOutcome:
    texte: str
    ocr_utilise: bool
    type_detecte: str | None
    sortie_brute: str
    tokens_entree: int = 0
    tokens_sortie: int = 0
    cout_estime: float = 0.0


def estimate_cost(settings: Settings, tokens_in: int, tokens_out: int) -> float:
    return (
        tokens_in * settings.ai_price_input_per_mtok
        + tokens_out * settings.ai_price_output_per_mtok
    ) / 1_000_000


def run_extraction(pdf_path: Path, settings: Settings, tentative: int = 0) -> ExtractionOutcome:
    """Extract text (OCR fallback), detect the type, route to the type's prompt + schema."""
    pdf = extract_text(pdf_path, settings.ocr_enabled, settings.ocr_lang)
    code = detect_type(pdf.texte)
    if code is None:
        # No type: an explicit, schema-invalid answer -> handled as a structure error.
        raw = json.dumps(
            {"type_diagnostic": None, "alertes": ["type de diagnostic non reconnu", *pdf.alertes]},
            ensure_ascii=False,
        )
        return ExtractionOutcome(pdf.texte, pdf.ocr_utilise, None, raw)
    provider = get_provider(settings, ocr=pdf.ocr_utilise)
    out = provider.extract(pdf.texte, code, tentative)
    if pdf.alertes and provider.name == "litellm":
        try:
            payload = json.loads(out.sortie_brute)
            payload.setdefault("alertes", []).extend(pdf.alertes)
            out.sortie_brute = json.dumps(payload, ensure_ascii=False)
        except (json.JSONDecodeError, AttributeError):
            pass  # left to the tolerant parser / structure retry
    return ExtractionOutcome(
        texte=pdf.texte,
        ocr_utilise=pdf.ocr_utilise,
        type_detecte=code.value,
        sortie_brute=out.sortie_brute,
        tokens_entree=out.tokens_entree,
        tokens_sortie=out.tokens_sortie,
        cout_estime=estimate_cost(settings, out.tokens_entree, out.tokens_sortie),
    )
