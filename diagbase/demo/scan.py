"""Turn a text PDF into a fake "scanned" PDF: raster image only, no text layer."""

from __future__ import annotations

import io
import random

import pypdfium2 as pdfium
from PIL import Image, ImageDraw
from reportlab.lib.pagesizes import A4
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen.canvas import Canvas

SCAN_DPI = 300


def scan_pdf(pdf_bytes: bytes, rng: random.Random, dpi: int = SCAN_DPI) -> bytes:
    """Rasterise every page, apply a light rotation + speckle noise, rebuild an image PDF.

    Deterministic for a given ``rng`` state (no unseeded noise source is used).
    """
    pdf = pdfium.PdfDocument(pdf_bytes)
    out = io.BytesIO()
    canvas = Canvas(out, pagesize=A4, invariant=1)
    canvas.setTitle("Numérisation")
    canvas.setAuthor("DiagBase demo")
    canvas.setCreator("DiagBase demo scanner")
    try:
        for i in range(len(pdf)):
            page = pdf[i]
            bitmap = page.render(scale=dpi / 72, grayscale=True)
            img = bitmap.to_pil().convert("L")
            page.close()
            img = _degrade(img, rng)
            canvas.drawImage(ImageReader(img), 0, 0, width=A4[0], height=A4[1])
            canvas.showPage()
    finally:
        pdf.close()
    canvas.save()
    return out.getvalue()


def _degrade(img: Image.Image, rng: random.Random) -> Image.Image:
    angle = rng.uniform(-0.9, 0.9)
    img = img.rotate(angle, resample=Image.Resampling.BICUBIC, fillcolor=255)
    # Slightly greyish paper.
    img = img.point(lambda v: min(v, 246))
    draw = ImageDraw.Draw(img)
    w, h = img.size
    for _ in range(2500):
        x, y = rng.randrange(w), rng.randrange(h)
        grey = rng.randrange(90, 200)
        if rng.random() < 0.15:
            draw.ellipse((x, y, x + 2, y + 2), fill=grey)
        else:
            draw.point((x, y), fill=grey)
    return img
