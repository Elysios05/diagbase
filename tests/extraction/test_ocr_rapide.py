"""Faster scanned pages (issue #109): same OCR text and word boxes, less time.

The page image is given to tesseract once per image as an uncompressed TIFF, in one grey
channel when the page has no colour, the three readings may run side by side, and the rule
erasing uses Pillow operations. None of this may change a single word: checked here on
synthetic images (no tesseract needed) and, when tesseract (fra) is installed, on generated
scans."""

from __future__ import annotations

import json
import random
import shutil
from pathlib import Path
from typing import Any

import pytest
from PIL import Image, ImageFilter

from diagbase.extraction import pdftext
from diagbase.extraction.pdftext import _min3x3, grey_if_colourless, parallel_reads


def _random_image(rnd: random.Random, width: int, height: int) -> Image.Image:
    data = bytes(rnd.choice((0, 0, 255, 128, 37)) for _ in range(width * height))
    return Image.frombytes("L", (width, height), data)


@pytest.mark.parametrize("size", [(1, 1), (1, 6), (6, 1), (2, 2), (3, 8), (31, 17)])
def test_minimum_3x3_identique_au_filtre_de_pillow(size):
    rnd = random.Random(size[0] * 100 + size[1])
    for _ in range(20):
        image = _random_image(rnd, *size)
        expected = image.filter(ImageFilter.MinFilter(3))
        assert _min3x3(image).tobytes() == expected.tobytes()


def test_effacement_des_traits_inchange_sur_une_grille():
    # A drawn grid: rules erased exactly as with the former MinFilter(3).
    from PIL import ImageDraw

    image = Image.new("RGB", (600, 400), "white")
    draw = ImageDraw.Draw(image)
    for y in (50, 150, 250):
        draw.line((20, y, 580, y), fill="black", width=2)
    for x in (20, 300, 580):
        draw.line((x, 50, x, 250), fill="black", width=2)
    draw.text((40, 90), "Chambre 1", fill="black")
    ink = image.convert("L").point(lambda v: 0 if v < pdftext.INK_LEVEL else 255)
    assert _min3x3(ink).tobytes() == ink.filter(ImageFilter.MinFilter(3)).tobytes()


def test_page_grise_lue_sur_un_seul_canal():
    grey = Image.new("RGB", (40, 30), (200, 200, 200))
    grey.putpixel((5, 5), (12, 12, 12))
    out = grey_if_colourless(grey)
    assert out.mode == "L"
    assert out.size == grey.size
    assert out.convert("RGB").tobytes() == grey.tobytes()  # same pixels


def test_page_en_couleur_inchangee():
    colour = Image.new("RGB", (40, 30), "white")
    colour.putpixel((7, 3), (200, 10, 10))
    assert grey_if_colourless(colour) is colour
    grey = Image.new("L", (4, 4), 0)
    assert grey_if_colourless(grey) is grey


def test_reglage_des_lectures_paralleles(monkeypatch):
    monkeypatch.setenv("DIAGBASE_OCR_LECTURES_PARALLELES", "1")
    assert parallel_reads() == 1
    monkeypatch.setenv("DIAGBASE_OCR_LECTURES_PARALLELES", "8")
    assert parallel_reads() == 3  # never more than the 3 readings of a page
    for invalid in ("0", "", "beaucoup"):
        monkeypatch.setenv("DIAGBASE_OCR_LECTURES_PARALLELES", invalid)
        assert 1 <= parallel_reads() <= 3
    monkeypatch.delenv("DIAGBASE_OCR_LECTURES_PARALLELES")
    monkeypatch.setattr(pdftext, "_default_parallel_reads", lambda: 2)
    assert parallel_reads() == 2


def _blank_pdf(path: Path) -> Path:
    from reportlab.pdfgen import canvas

    c = canvas.Canvas(str(path), pagesize=(200, 100))
    c.showPage()
    c.save()
    return path


def _fake_data(words: list[tuple[str, int, int]]) -> dict[str, list[Any]]:
    return {
        "text": [w[0] for w in words],
        "conf": [90.0] * len(words),
        "block_num": [1] * len(words),
        "par_num": [1] * len(words),
        "line_num": [1] * len(words),
        "left": [w[1] for w in words],
        "top": [w[2] for w in words],
        "width": [60] * len(words),
        "height": [20] * len(words),
    }


@pytest.mark.parametrize("parallele", ["1", "3"])
def test_trois_lectures_sur_des_tiff_non_compresses(tmp_path, monkeypatch, parallele):
    import pytesseract

    monkeypatch.setenv("DIAGBASE_OCR_LECTURES_PARALLELES", parallele)
    calls: list[tuple[str, str, str, int]] = []

    def fake(image: Any, **kwargs: Any) -> dict[str, list[Any]]:
        assert isinstance(image, str)  # a file of ours: pytesseract writes no PNG
        with Image.open(image) as img:
            calls.append((Path(image).name, kwargs["config"], img.mode, img.info["compression"]))
        if "sans_traits" in image:
            return _fake_data([("Nom", 40, 40), ("Exemple", 200, 40)])
        return _fake_data([("Nom", 40, 40), ("Exemp1e", 200, 40)])

    monkeypatch.setattr(pytesseract, "image_to_data", fake)
    texte, page = pdftext._ocr_page(_blank_pdf(tmp_path / "scan.pdf"), 0, "fra")
    assert sorted(calls) == [
        ("page.tif", "--psm 4", "L", "raw"),
        ("page.tif", "--psm 6", "L", "raw"),
        ("sans_traits.tif", "--psm 4", "L", "raw"),
    ]
    assert texte == "Nom Exemp1e"  # same confidence: the reading with the rules is kept
    assert page["ocr"] is True and [m[0] for m in page["mots"]] == ["Nom", "Exemp1e"]


def _tesseract_fra() -> bool:
    if shutil.which("tesseract") is None:
        return False
    try:
        import pytesseract

        return "fra" in pytesseract.get_languages()
    except Exception:
        return False


@pytest.mark.skipif(not _tesseract_fra(), reason="tesseract (fra) absent")
def test_scan_reel_meme_texte_et_memes_mots(tmp_path, monkeypatch):
    """A generated scan read sequentially in three colour channels (as before #109) and read
    in parallel in one grey channel: the very same text and word boxes."""
    from diagbase.domaines.immobilier.demo.generator import generate

    generate(tmp_path, n=20, seed=42, docx_ratio=0)
    verite = json.loads((tmp_path / "verite_terrain.json").read_text(encoding="utf-8"))
    scan = tmp_path / "pdf" / next(e["fichier"] for e in verite if e["scanne"])

    monkeypatch.setenv("DIAGBASE_OCR_LECTURES_PARALLELES", "1")
    monkeypatch.setattr(pdftext, "grey_if_colourless", lambda image: image)
    before = pdftext._ocr_page(scan, 0, "fra")
    monkeypatch.undo()

    monkeypatch.setenv("DIAGBASE_OCR_LECTURES_PARALLELES", "3")
    after = pdftext._ocr_page(scan, 0, "fra")
    assert before[0].strip()
    assert after == before
