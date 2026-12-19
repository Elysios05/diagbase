"""Synthetic Word (.docx) reports for the extraction tests, built from the demo generator.

The demo set has no Word documents yet (issue #31, team Données). Until then, each fictitious
report of the generator is rewritten as a .docx the way a person would type it in Word:
the cabinet name in the page header, the « Document fictif » line in the footer, grids and
compact « Abbr.: value | … » lines as Word tables, label/value pairs of the « tableau » layout
as a two-column table, dotted form lines as « label<TAB>value », narrative paragraphs unwrapped
(one Word paragraph per sentence block, not one per PDF line). Only synthetic data.
"""

from __future__ import annotations

import copy
import io
import re
from pathlib import Path
from typing import Any

import docx
from docx.document import Document as DocxDocument

from diagbase.domaines.immobilier import extraction as h
from diagbase.domaines.immobilier.demo import generator as g
from diagbase.extraction.pdftext import extract_text

_LABELS = sorted((lab for labs in h.LABELS.values() for lab in labs), key=len, reverse=True)
_DOTS = re.compile(r"\s*\.{3,}\s*")


def _label_value(line: str) -> tuple[str, str] | None:
    for lab in _LABELS:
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
        if layout == "tableau" and (lv := _label_value(line)) is not None:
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
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def build_docx_set(out_dir: Path, n: int, seed: int) -> list[dict[str, Any]]:
    """``n`` reports of the demo plan as .docx (scanned ones too: a Word file has text);
    returns their ground truth, ``fichier`` pointing to the .docx."""
    out_dir.mkdir(parents=True, exist_ok=True)
    entries = []
    for spec in g.plan_documents(g.build_referentiel(seed), n, seed):
        spec = copy.copy(spec)
        spec.scanne = False
        entry = g._entry(spec)
        pdf = out_dir / spec.fichier
        pdf.write_bytes(g.render_spec(spec, entry["attendu"], seed))
        texte = extract_text(pdf, ocr_enabled=False).texte
        pdf.unlink()
        entry["fichier"] = spec.fichier.replace(".pdf", ".docx")
        entry["scanne"] = False
        (out_dir / entry["fichier"]).write_bytes(docx_from_text(texte, spec.cabinet.layout))
        entries.append(entry)
    return entries
