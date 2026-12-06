"""Word (.docx) text extraction, in the same text format as :mod:`pdftext`.

A .docx is read in document order: paragraphs as lines, tables as ``cell | cell | cell`` rows
(the format of grid rows rebuilt from a PDF), headers first and footers last. Only what is
displayed is read: deleted revisions and field instructions are skipped, inserted revisions
are kept (the document as it reads once the changes are accepted, with an alert).

Nothing is guessed: a checkbox is rendered as ``☒`` / ``☐`` and the line is flagged (the
heuristic extractor does not read verdicts from such lines), text boxes are read after the
paragraph that anchors them, and images are never OCR-ed (an alert says so).
"""

from __future__ import annotations

import logging
import zipfile
from collections.abc import Iterator
from pathlib import Path
from typing import Any

from diagbase.extraction.pdftext import PdfText

log = logging.getLogger(__name__)

_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
_W14 = "{http://schemas.microsoft.com/office/word/2010/wordml}"
_MC_FALLBACK = "{http://schemas.openxmlformats.org/markup-compatibility/2006}Fallback"
_DRAWING_BLIP = "{http://schemas.openxmlformats.org/drawingml/2006/main}blip"

OLE_MAGIC = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"  # Word 97-2003 (.doc), and other OLE files
CHECKED, UNCHECKED = "☒", "☐"
#: Glyphs that Word fonts use for checkboxes (content controls, symbols, typed characters).
CHECKBOX_GLYPHS = frozenset("☐☑☒")
#: Symbol-font code points (``w:sym``) that render as a checkbox, checked or not.
_SYM_CHECKED = {"F0FE", "F0FD", "F078", "F0FB"}
_SYM_UNCHECKED = {"F06F", "F0A8", "F071", "F072"}

ALERTE_CASE_A_COCHER = "case à cocher : verdict à lire sur le document"
ALERTE_REVISIONS = (
    "modifications suivies non acceptées : texte lu avec les modifications appliquées"
)
ALERTE_IMAGES = "images du document Word non lues (pas d'OCR sur les documents Word)"
ALERTE_DOC = "format Word 97-2003 (.doc) non pris en charge : enregistrer le document en .docx"


def is_docx(path: Path) -> bool:
    """True for an Office Open XML word-processing file, whatever its file name."""
    try:
        with zipfile.ZipFile(path) as z:
            return "word/document.xml" in z.namelist()
    except (OSError, zipfile.BadZipFile):
        return False


def is_legacy_doc(path: Path) -> bool:
    try:
        with path.open("rb") as f:
            return f.read(8) == OLE_MAGIC
    except OSError:
        return False


class _Reader:
    """Walks the XML of one story (body, header, footer) and collects lines and findings."""

    def __init__(self) -> None:
        self.checkboxes: list[str] = []
        self.revisions = False
        self.images = False

    # -- inline content ---------------------------------------------------------------
    def _inline(self, el: Any, out: list[str], boxes: list[list[str]]) -> None:
        for child in el:
            tag = child.tag
            if not isinstance(tag, str) or tag == _MC_FALLBACK:
                continue  # comments / processing instructions; Fallback duplicates Choice
            if tag == _W + "txbxContent":
                box: list[str] = []
                self._blocks(child, box)
                boxes.append(box)
                continue
            if tag in (_W + "del", _W + "moveFrom"):
                self.revisions = True
                continue
            if tag in (_W + "ins", _W + "moveTo"):
                self.revisions = True
            if tag == _W + "t":
                out.append(child.text or "")
            elif tag in (_W + "tab", _W + "ptab"):
                out.append("\t")
            elif tag in (_W + "br", _W + "cr"):
                out.append("\n")
            elif tag == _W + "noBreakHyphen":
                out.append("-")
            elif tag == _W + "sym":
                out.append(self._symbol(child))
            elif tag == _W + "checkBox":  # legacy form field (FORMCHECKBOX)
                out.append(CHECKED if self._legacy_checked(child) else UNCHECKED)
            elif tag == _W14 + "checkbox":
                pass  # content-control checkbox: its glyph is in the w:t of the control
            elif tag == _DRAWING_BLIP:
                self.images = True
            else:
                self._inline(child, out, boxes)

    @staticmethod
    def _symbol(sym: Any) -> str:
        char = (sym.get(_W + "char") or "").upper()
        if char in _SYM_CHECKED:
            return CHECKED
        if char in _SYM_UNCHECKED:
            return UNCHECKED
        try:
            code = int(char, 16)
        except ValueError:
            return ""
        return chr(code - 0xF000) if 0xF020 <= code <= 0xF0FF else chr(code)

    @staticmethod
    def _legacy_checked(box: Any) -> bool:
        for tag in ("checked", "default"):
            node = box.find(_W + tag)
            if node is not None:
                return node.get(_W + "val", "1") not in ("0", "false")
        return False

    def _paragraph(self, p: Any) -> list[str]:
        parts: list[str] = []
        boxes: list[list[str]] = []
        self._inline(p, parts, boxes)
        text = "".join(parts)
        if any(c in CHECKBOX_GLYPHS for c in text):
            text = text.replace("", UNCHECKED).replace("", UNCHECKED)
            text = text.replace("", CHECKED).replace("", CHECKED)
        lines = [" ".join(seg.replace("\t", " ").split()) for seg in text.split("\n")]
        for box in boxes:
            lines.extend(box)
        return [ln for ln in lines if ln]

    # -- block content ----------------------------------------------------------------
    def _blocks(self, container: Any, out: list[str]) -> None:
        for child in container:
            tag = child.tag
            if tag == _W + "p":
                out.extend(self._paragraph(child))
            elif tag == _W + "tbl":
                out.extend(self._table(child))
            elif tag in (_W + "sdt", _W + "customXml", _W + "sdtContent"):
                inner = child.find(_W + "sdtContent") if tag == _W + "sdt" else child
                if inner is not None:
                    self._blocks(inner, out)
            elif tag in (_W + "del", _W + "moveFrom"):
                self.revisions = True
            elif tag in (_W + "ins", _W + "moveTo"):
                self.revisions = True
                self._blocks(child, out)

    def _cells(self, tr: Any) -> Iterator[Any]:
        """Cells of a row in order, content-control wrappers included."""
        for child in tr:
            if child.tag == _W + "tc":
                yield child
            elif child.tag in (_W + "sdt", _W + "customXml"):
                inner = child.find(_W + "sdtContent") if child.tag == _W + "sdt" else child
                if inner is not None:
                    yield from self._cells(inner)

    def _rows(self, tbl: Any) -> Iterator[Any]:
        for child in tbl:
            if child.tag == _W + "tr":
                yield child
            elif child.tag in (_W + "sdt", _W + "customXml"):
                inner = child.find(_W + "sdtContent") if child.tag == _W + "sdt" else child
                if inner is not None:
                    yield from self._rows(inner)

    def _table(self, tbl: Any) -> list[str]:
        """One line per row, ``cell | cell``; a cell merged over several columns is read once,
        a cell continued from the row above (vertical merge) is an empty cell; a nested table
        is read as lines of its own after the row."""
        lines: list[str] = []
        for tr in self._rows(tbl):
            cells: list[str] = []
            nested: list[str] = []
            for tc in self._cells(tr):
                parts: list[str] = []
                for child in tc:
                    if child.tag == _W + "tbl":
                        nested.extend(self._table(child))
                    elif child.tag != _W + "tcPr":
                        self._blocks([child], parts)
                vmerge = tc.find(f"{_W}tcPr/{_W}vMerge")
                continued = vmerge is not None and vmerge.get(_W + "val") in (None, "continue")
                cells.append("" if continued else " ".join(parts))
            while cells and not cells[-1]:
                cells.pop()
            if any(cells):
                lines.append(" | ".join(cells))
            lines.extend(nested)
        return lines

    def story(self, root: Any) -> list[str]:
        out: list[str] = []
        self._blocks(root, out)
        return out


def _flag_checkboxes(lines: list[str]) -> list[str]:
    return [
        f"{ALERTE_CASE_A_COCHER} (« {ln} »)"
        for ln in lines
        if CHECKED in ln or UNCHECKED in ln or "☑" in ln
    ]


def extract_docx_text(path: Path) -> PdfText:
    """Text of a .docx in the format of :func:`pdftext.extract_text` (no OCR, one « page »)."""
    if is_legacy_doc(path):
        return PdfText("", False, [ALERTE_DOC], 0)
    try:
        import docx  # python-docx

        document = docx.Document(str(path))
    except Exception as exc:  # corrupt zip, missing part, not a word document
        log.warning("unreadable Word document %s: %s", path, exc)
        return PdfText("", False, [f"document Word illisible : {exc}"], 0)

    reader = _Reader()
    headers: list[str] = []
    footers: list[str] = []
    seen: set[int] = set()  # a header part may be shared by several sections
    for section in document.sections:
        for part_owner, out in (
            (section.first_page_header, headers),
            (section.header, headers),
            (section.first_page_footer, footers),
            (section.footer, footers),
        ):
            if part_owner.is_linked_to_previous:
                continue
            element = part_owner._element  # w:hdr / w:ftr
            if id(element) in seen:
                continue
            seen.add(id(element))
            for line in reader.story(element):
                if line not in out:
                    out.append(line)
    body = reader.story(document.element.body)
    lines = [*headers, *body, *footers]

    alertes = _flag_checkboxes(lines)
    if reader.revisions:
        alertes.append(ALERTE_REVISIONS)
    if reader.images:
        alertes.append(ALERTE_IMAGES)
    if not lines:
        alertes.append("document Word sans texte")
    texte = "[page 1]\n" + "\n".join(lines) if lines else ""
    return PdfText(texte, False, alertes, 1 if lines else 0)
