"""Optional reading of scanned pages with Docling (layout and table models, run locally).

Docling is heavy (torch, layout and table models): it is an optional extra, ``.[layout]``, never
required. Without it :func:`docling_available` is false and the scans are read by tesseract
only (:mod:`diagbase.extraction.pdftext`). The choice is made by ``DIAGBASE_LECTURE_SCAN``
(see :func:`diagbase.extraction.pdftext.scan_reading`).

Docling is asked for a full-page OCR by the tesseract command line (the same engine and
language as the default reading); what it adds is the page layout: paragraphs, and tables
read cell by cell. Its document is turned into the text format of the rest of the extraction
(one line per paragraph, table rows as ``cell | cell``) and into the word boxes used to locate
the values. Docling only gives a box per paragraph or per table cell, not per word: the zones
of the values read this way are those of their cell or paragraph, cut in proportion of the
characters (:meth:`diagbase.extraction.localisation._Page.boxes`).
"""

from __future__ import annotations

import functools
import importlib.util
import logging
from collections.abc import Iterable
from pathlib import Path
from typing import Any

from diagbase.pdfium_verrou import PDFIUM

log = logging.getLogger(__name__)

DOCUMENT_TIMEOUT_S = 120.0
OCR_SCALE = 300 / 72  # tesseract reads the page at 300 dpi, as the default reading


def docling_available() -> bool:
    """True when the ``.[layout]`` extra (Docling) is installed."""
    return importlib.util.find_spec("docling") is not None


@functools.cache
def _converter(lang: str) -> Any:
    """One Docling converter per OCR language: building it loads the models (seconds)."""
    from docling.datamodel.base_models import InputFormat
    from docling.datamodel.pipeline_options import (
        OcrMode,
        PdfPipelineOptions,
        TesseractCliOcrOptions,
    )
    from docling.document_converter import DocumentConverter, PdfFormatOption

    options = PdfPipelineOptions(
        do_ocr=True,
        do_table_structure=True,
        document_timeout=DOCUMENT_TIMEOUT_S,
        ocr_options=TesseractCliOcrOptions(lang=[lang], mode=OcrMode.FULL_PAGE, scale=OCR_SCALE),
    )
    converter = DocumentConverter(
        format_options={InputFormat.PDF: PdfFormatOption(pipeline_options=options)}
    )
    # Load the models now (downloaded on first use): a missing model fails here, once, not on
    # every page.
    converter.initialize_pipeline(InputFormat.PDF)
    return converter


def read_page(path: Path, index: int, lang: str = "fra") -> tuple[str, dict[str, Any]]:
    """Text of page ``index`` (from 0) of a scanned PDF read by Docling, and its word boxes
    (same shape as :attr:`diagbase.extraction.pdftext.PdfText.pages`). Raises on failure: the
    caller falls back on tesseract."""
    converter = _converter(lang)
    # Docling renders the page with pdfium in this process: same lock as every pdfium call.
    with PDFIUM:
        result = converter.convert(path, page_range=(index + 1, index + 1))
    from docling_core.types.doc import ContentLayer

    doc = result.document
    page = doc.pages.get(index + 1) or next(iter(doc.pages.values()))
    # Page headers and footers (« furniture ») are read too, as by tesseract; so is the text
    # Docling finds inside a region it took for a picture.
    items = doc.iterate_items(
        included_content_layers={ContentLayer.BODY, ContentLayer.FURNITURE},
        traverse_pictures=True,
    )
    return items_to_page(items, float(page.size.width), float(page.size.height))


def items_to_page(
    items: Iterable[tuple[Any, int]], width: float, height: float
) -> tuple[str, dict[str, Any]]:
    """Text and word boxes of the items of a one-page Docling document, in reading order
    (``DoclingDocument.iterate_items()``).

    Paragraphs (titles, list items, headers and footers included) give one line each; a table
    gives one line per row, ``cell | cell``, trailing empty cells dropped (as the tesseract
    reading of a grid). A cell spanning several columns is written once; the rows covered by a
    cell spanning several rows get an empty cell (nothing is copied)."""
    lines: list[str] = []
    words: list[list[Any]] = []
    for item, _level in items:
        grid = getattr(getattr(item, "data", None), "grid", None)  # tables only
        if grid is not None:
            for i, row in enumerate(grid):
                cells: list[str] = []
                for j, cell in enumerate(row):
                    if cell.start_col_offset_idx != j:
                        continue  # same cell as the previous column (column span)
                    if cell.start_row_offset_idx != i:
                        cells.append("")  # covered by a cell of a row above (row span)
                        continue
                    text = " ".join(cell.text.split())
                    cells.append(text)
                    box = _box(text, cell.bbox, height)
                    if box:
                        words.append(box)
                line = " | ".join(cells).rstrip(" |")
                if line:
                    lines.append(line)
            continue
        text = " ".join(str(getattr(item, "text", "") or "").split())
        if not text:
            continue  # pictures, groups
        lines.append(text)
        prov = getattr(item, "prov", None) or []
        box = _box(text, prov[0].bbox if prov else None, height)
        if box:
            words.append(box)
    page = {
        "largeur": round(width, 2),
        "hauteur": round(height, 2),
        "ocr": True,
        "mots": words,
    }
    return "\n".join(lines), page


def _box(text: str, bbox: Any, page_height: float) -> list[Any] | None:
    """``[text, x0, top, x1, bottom]`` in PDF points, origin top left; ``None`` without box."""
    if not text or bbox is None:
        return None
    b = bbox.to_top_left_origin(page_height)
    return [text, round(b.l, 2), round(b.t, 2), round(b.r, 2), round(b.b, 2)]
