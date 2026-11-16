"""PDF text extraction: text layer first (pdfplumber), OCR fallback (tesseract) when a page
has no text. Lines are rebuilt from word positions so that grid rows (control points,
materials) keep their columns, rendered as ``cell | cell | cell``; this helps both the AI
and the deterministic mock extractor."""

from __future__ import annotations

import logging
import os
import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import Any

log = logging.getLogger(__name__)

MIN_CHARS_PER_PAGE = 40
OCR_DPI = 300
OCR_TIMEOUT_S = 60
# Tesseract is multi-threaded (OpenMP): several workers each spawning N threads thrash the
# CPU (minutes per page). One thread per OCR process scales with the number of workers.
os.environ.setdefault("OMP_THREAD_LIMIT", "1")
GRID_HEADERS = {
    "code",
    "point",
    "libellé",
    "libelle",
    "résultat",
    "resultat",
    "rés.",
    "res.",
    "localisation",
    "loc.",
    "observation",
    "obs.",
    "matériau",
    "materiau",
    "mat.",
    "risque",
    "exposition",
    "expo.",
}
COLUMN_TOLERANCE = 3.0


@dataclass
class Word:
    text: str
    x0: float
    top: float


def _group_lines(words: list[Word], tolerance: float) -> list[list[Word]]:
    lines: list[list[Word]] = []
    for w in sorted(words, key=lambda w: (round(w.top), w.x0)):
        if lines and abs(lines[-1][0].top - w.top) <= tolerance:
            lines[-1].append(w)
        else:
            lines.append([w])
    return [sorted(line, key=lambda w: w.x0) for line in lines]


def _is_header(line: list[Word]) -> bool:
    tokens = {w.text.lower() for w in line}
    return len(tokens & GRID_HEADERS) >= 3


def render_lines(words: list[Word], line_tolerance: float = 3.0) -> str:
    """Rebuild text; rows below a grid header are split into ``|``-separated cells."""
    return _render(_group_lines(words, line_tolerance))


def _merge_split_headers(lines: list[list[Word]]) -> list[list[Word]]:
    """OCR sometimes cuts a grid header in two lines (« Code | Risque » / « Expo. »)."""
    out: list[list[Word]] = []
    for line in lines:
        tokens = {w.text.lower() for w in line}
        if (
            out
            and line
            and tokens <= GRID_HEADERS
            and len({w.text.lower() for w in out[-1]} & GRID_HEADERS) >= 2
        ):
            out[-1] = sorted(out[-1] + line, key=lambda w: w.x0)
        else:
            out.append(line)
    return out


def _render(lines: list[list[Word]]) -> str:
    out: list[str] = []
    columns: list[float] | None = None
    for line in _merge_split_headers(lines):
        if not line:
            continue
        if _is_header(line):
            columns = [w.x0 for w in line if w.text.lower() in GRID_HEADERS]
            out.append(
                " | ".join(w.text for w in line if w.text.lower() in GRID_HEADERS).replace(
                    "Point", "Point de contrôle"
                )
            )
            continue
        if columns and line[0].x0 <= columns[0] + 25 and _looks_like_row(line):
            cells = [""] * len(columns)
            for w in line:
                idx = max(
                    (i for i, x in enumerate(columns) if w.x0 + COLUMN_TOLERANCE >= x), default=0
                )
                cells[idx] = f"{cells[idx]} {w.text}".strip()
            out.append(" | ".join(cells).rstrip(" |"))
            continue
        columns = None
        out.append(" ".join(w.text for w in line))
    return "\n".join(out)


def render_ocr_data(data: dict[str, list[Any]], scale: float) -> str:
    """Text from tesseract word boxes: tesseract's own line grouping (robust to a slight skew),
    then the same column assignment as the text layer for grid rows."""
    groups: dict[tuple[int, int, int], list[Word]] = {}
    tops: dict[tuple[int, int, int], float] = {}
    for i, text in enumerate(data["text"]):
        if not str(text).strip() or float(data["conf"][i]) < 0:
            continue
        key = (int(data["block_num"][i]), int(data["par_num"][i]), int(data["line_num"][i]))
        word = Word(str(text), data["left"][i] * scale, data["top"][i] * scale)
        groups.setdefault(key, []).append(word)
        tops[key] = min(tops.get(key, word.top), word.top)
    ordered = sorted(groups, key=lambda k: (tops[k], k))
    return _render([sorted(groups[k], key=lambda w: w.x0) for k in ordered])


def _looks_like_row(line: list[Word]) -> bool:
    first = line[0].text
    return not first.lower().startswith("document") and len(line) >= 2


def _text_layer(path: Path) -> list[str]:
    import pdfplumber

    pages: list[str] = []
    with pdfplumber.open(path) as pdf:
        for page in pdf.pages:
            words = [
                Word(w["text"], float(w["x0"]), float(w["top"]))
                for w in page.extract_words(keep_blank_chars=False, use_text_flow=False)
            ]
            pages.append(render_lines(words))
    return pages


def ocr_available() -> bool:
    return shutil.which("tesseract") is not None


def _ocr_page(path: Path, index: int, lang: str) -> str:
    import pypdfium2 as pdfium
    import pytesseract

    pdf = pdfium.PdfDocument(str(path))
    try:
        image = pdf[index].render(scale=OCR_DPI / 72).to_pil()
    finally:
        pdf.close()
    # psm 4 (one column of variable-size text) copes best with skewed scans; psm 6 (one
    # uniform block) keeps dotted-leader forms together. Keep the one with more fields.
    from diagbase.extraction.heuristique import Document

    best, best_score = "", -1
    scale = 72 / OCR_DPI  # back to PDF points, same geometry as the text layer
    for psm in (4, 6):
        try:
            data = pytesseract.image_to_data(
                image,
                lang=lang,
                config=f"--psm {psm}",
                timeout=OCR_TIMEOUT_S,
                output_type=pytesseract.Output.DICT,
            )
        except RuntimeError:  # pytesseract raises RuntimeError on timeout
            log.warning("OCR psm %s timed out after %s s", psm, OCR_TIMEOUT_S)
            continue
        text = render_ocr_data(data, scale)
        score = len(Document(text).kv)
        if score > best_score:
            best, best_score = text, score
    return best


@dataclass
class PdfText:
    texte: str
    ocr_utilise: bool
    alertes: list[str]
    nb_pages: int


def extract_text(path: Path, ocr_enabled: bool = True, lang: str = "fra") -> PdfText:
    alertes: list[str] = []
    try:
        pages = _text_layer(path)
    except Exception as exc:  # unreadable PDF: try OCR on the rendered pages
        log.warning("text layer unreadable for %s: %s", path, exc)
        alertes.append(f"couche texte illisible : {exc}")
        pages = []
    if not pages:
        try:
            import pypdfium2 as pdfium

            doc = pdfium.PdfDocument(str(path))
            pages = [""] * len(doc)
            doc.close()
        except Exception as exc:
            return PdfText("", False, [*alertes, f"PDF illisible : {exc}"], 0)
    ocr_used = False
    for i, page_text in enumerate(pages):
        if len(page_text.strip()) >= MIN_CHARS_PER_PAGE:
            continue
        if not ocr_enabled:
            alertes.append(f"page {i + 1} sans texte (OCR désactivé)")
            continue
        if not ocr_available():
            alertes.append(f"page {i + 1} sans texte et tesseract absent : OCR impossible")
            continue
        try:
            pages[i] = _ocr_page(path, i, lang)
            ocr_used = True
        except Exception as exc:
            alertes.append(f"OCR en échec page {i + 1} : {exc}")
    if ocr_used:
        alertes.append("texte obtenu par OCR : valeurs à vérifier")
    texte = "\n\n".join(f"[page {i + 1}]\n{t}" for i, t in enumerate(pages))
    return PdfText(texte, ocr_used, alertes, len(pages))
