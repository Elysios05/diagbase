"""PDF assembly shared by the bundles of the domains: plain pages, concatenation, stable bytes.

Generic part of the demo bundles (docs/domaines.md §1.4); no import from the project.
"""

from __future__ import annotations

import hashlib
import io
import re

import pypdfium2 as pdfium
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen.canvas import Canvas

from diagbase.demo.pdf import FOOTER


def _page_pdf(lignes: list[tuple[str, int, str]]) -> bytes:
    """A one-page PDF of (font, size, text) lines, top to bottom."""
    buf = io.BytesIO()
    canvas = Canvas(buf, pagesize=A4, invariant=1)
    y = A4[1] - 90
    for font, size, text in lignes:
        canvas.setFont(font, size)
        canvas.drawString(60, y, text)
        y -= size + 12
    canvas.setFont("Helvetica", 7)
    canvas.drawString(40, 22, FOOTER)
    canvas.showPage()
    canvas.save()
    return buf.getvalue()


def _nb_pages(pdf: bytes) -> int:
    doc = pdfium.PdfDocument(pdf)
    try:
        return len(doc)
    finally:
        doc.close()


# PDFium stamps the saved file with the current time and a random /ID. To keep the bytes
# reproducible, the date is fixed and the /ID becomes a hash of the content. Replacements have the
# same length, so the byte offsets of the PDF (xref table) stay valid.
_CREATION_DATE = re.compile(rb"(/CreationDate\(D:)\d{14}")
_ID = re.compile(rb"/ID\[<([0-9A-Fa-f]{32})><([0-9A-Fa-f]{32})>\]")


def _reproductible(pdf: bytes) -> bytes:
    pdf = _CREATION_DATE.sub(rb"\g<1>20000101000000", pdf)
    sans_id = _ID.sub(b"/ID[<" + b"0" * 32 + b"><" + b"0" * 32 + b">]", pdf)
    empreinte = hashlib.md5(sans_id, usedforsecurity=False).hexdigest().upper().encode()
    return _ID.sub(b"/ID[<" + empreinte + b"><" + empreinte + b">]", pdf)


def _concatener(parties: list[bytes]) -> bytes:
    dest = pdfium.PdfDocument.new()
    sources = [pdfium.PdfDocument(p) for p in parties]
    try:
        for src in sources:
            dest.import_pages(src)
        buf = io.BytesIO()
        dest.save(buf)
        return _reproductible(buf.getvalue())
    finally:
        for src in sources:
            src.close()
        dest.close()
