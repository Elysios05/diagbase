"""Word (.docx) rendering of the fictitious reports (issue #31).

A report of the demo is first rendered as a PDF by its cabinet layout; the text layer of that PDF
is then rewritten as a .docx the way a person would type it in Word: the cabinet name in the page
header, the « Document fictif » line in the footer, grids and compact « Abbr.: value | … » lines
as Word tables, label/value pairs of the « tableau » layout as a two-column table, dotted form
lines as « label<TAB>value », narrative paragraphs unwrapped. Same ground truth as the PDF.
Only synthetic data; deterministic (no timestamp is written by python-docx beyond its template).
"""

from __future__ import annotations

import io
import re
import tempfile
import zipfile
from datetime import UTC, datetime
from pathlib import Path

import docx
from docx.document import Document as DocxDocument

from diagbase.extraction.pdftext import extract_text

_DOTS = re.compile(r"\s*\.{3,}\s*")


def reading_labels() -> list[str]:
    """Reading labels of every domain, longest first (issue #186). Read from the registry at
    rendering time, never when this module is loaded (the registry imports the domains'
    generators, which import this module)."""
    from diagbase.domaines import DOMAINES

    labels = {
        lab
        for d in DOMAINES.values()
        for labs in d.extraction.reading_labels.values()
        for lab in labs
    }
    return sorted(labels, key=len, reverse=True)


def _label_value(line: str, labels: list[str]) -> tuple[str, str] | None:
    for lab in labels:
        rest = line[len(lab) :]
        if line.startswith(lab) and rest.startswith(" ") and rest.strip():
            return lab, rest.strip()
    return None


def _flush_table(doc: DocxDocument, rows: list[list[str]], header: bool) -> None:
    if not rows:
        return
    width = max(len(r) for r in rows)
    table = doc.add_table(rows=len(rows), cols=width)
    table.style = "Table Grid"
    for i, row in enumerate(rows):
        for j, cell in enumerate(row):
            table.cell(i, j).text = cell
            if header and i == 0:
                for run in table.cell(i, j).paragraphs[0].runs:
                    run.bold = True
    rows.clear()


_FIXED_DATE = datetime(2025, 1, 1, tzinfo=UTC)


def _deterministic_bytes(doc: DocxDocument) -> bytes:
    """Same bytes for the same content: fixed document dates and fixed zip entry dates."""
    props = doc.core_properties
    props.created = props.modified = props.last_printed = _FIXED_DATE
    props.author = props.last_modified_by = "DiagBase (démo fictive)"
    raw = io.BytesIO()
    doc.save(raw)
    out = io.BytesIO()
    with zipfile.ZipFile(raw) as src, zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as dst:
        for item in src.infolist():
            info = zipfile.ZipInfo(item.filename, date_time=(2025, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            dst.writestr(info, src.read(item.filename))
    return out.getvalue()


def docx_from_text(texte: str, layout: str) -> bytes:
    """A Word rendering of the text layer of a synthetic PDF report."""
    lines = [ln for ln in texte.splitlines() if ln.strip() and not ln.startswith("[page")]
    doc = docx.Document()
    section = doc.sections[0]
    footer = [ln for ln in lines if ln.startswith("Document fictif")]
    body = [ln for ln in lines if not ln.startswith("Document fictif")]
    section.header.paragraphs[0].text = body.pop(0)  # cabinet name
    for ln in footer[:1]:
        section.footer.paragraphs[0].text = ln

    labels = reading_labels()
    grid: list[list[str]] = []
    pairs: list[list[str]] = []
    paragraph: list[str] = []

    def flush_paragraph() -> None:
        if paragraph:
            doc.add_paragraph(" ".join(paragraph))
            paragraph.clear()

    for line in body:
        if " | " in line:
            flush_paragraph()
            _flush_table(doc, pairs, header=False)
            grid.append(line.split(" | "))
            continue
        _flush_table(doc, grid, header=True)
        if layout == "tableau" and (lv := _label_value(line, labels)) is not None:
            flush_paragraph()
            pairs.append(list(lv))
            continue
        _flush_table(doc, pairs, header=False)
        if layout == "formulaire" and _DOTS.search(line):
            flush_paragraph()
            label, value = _DOTS.split(line, maxsplit=1)
            doc.add_paragraph(f"{label}\t{value}")
            continue
        if layout == "narratif" and paragraph and line[:1].islower():
            paragraph.append(line)  # PDF line wrap inside a sentence
            continue
        flush_paragraph()
        paragraph.append(line)
    flush_paragraph()
    _flush_table(doc, grid, header=True)
    _flush_table(doc, pairs, header=False)
    return _deterministic_bytes(doc)


def docx_from_pdf(pdf: bytes, layout: str) -> bytes:
    """The Word version of a synthetic text PDF (no OCR: a Word file always has text)."""
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "rapport.pdf"
        path.write_bytes(pdf)
        texte = extract_text(path, ocr_enabled=False).texte
    return docx_from_text(texte, layout)
