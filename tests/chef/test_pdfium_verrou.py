"""Every pdfium call goes through the process-wide lock (pdfium is not thread-safe)."""

from __future__ import annotations

import re
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from reportlab.pdfgen import canvas

from diagbase.api.pages import nb_pages, rendre_page
from diagbase.pdfium_verrou import PDFIUM

ROOT = Path(__file__).resolve().parents[2] / "diagbase"


def test_every_pdfium_document_is_opened_under_the_lock() -> None:
    """A new ``PdfDocument(`` outside the demo generator must sit in a ``with PDFIUM:`` block."""
    offenders = []
    for path in ROOT.rglob("*.py"):
        if "demo" in path.parts:
            continue  # generator scripts run single-threaded, before the app starts
        lines = path.read_text(encoding="utf-8").splitlines()
        for i, line in enumerate(lines):
            if re.search(r"pdfium\.PdfDocument\(", line):
                indent = len(line) - len(line.lstrip())
                above = [ln for ln in lines[:i] if ln.strip()]
                guarded = any(
                    "with PDFIUM:" in ln and len(ln) - len(ln.lstrip()) < indent
                    for ln in above[-12:]
                )
                if not guarded:
                    offenders.append(f"{path.relative_to(ROOT)}:{i + 1}")
    assert offenders == []


def test_lock_is_reentrant() -> None:
    with PDFIUM, PDFIUM:
        assert True


def test_concurrent_page_rendering(tmp_path: Path) -> None:
    pdf = tmp_path / "doc.pdf"
    c = canvas.Canvas(str(pdf))
    for n in range(3):
        c.drawString(72, 720, f"Page {n + 1}")
        c.showPage()
    c.save()
    assert nb_pages(pdf) == 3

    def render(n: int) -> int:
        png = rendre_page(pdf, n % 3 + 1, 300)
        assert png is not None and png.startswith(b"\x89PNG")
        return threading.get_ident()

    with ThreadPoolExecutor(max_workers=6) as pool:
        list(pool.map(render, range(24)))
