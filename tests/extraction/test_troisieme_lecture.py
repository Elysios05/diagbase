"""Third OCR reading (issue #33): page read again with its table rules erased, kept row by row
where tesseract is more confident. Synthetic inputs only (no PDF, no tesseract needed)."""

from __future__ import annotations

from typing import Any

from PIL import Image, ImageDraw

from diagbase.extraction.pdftext import PAPER_LEVEL, erase_rules, render_best_rows


def _data(words: list[tuple[str, int, float, float, float, float]]) -> dict[str, Any]:
    """Tesseract-like dict from (text, line_num, left, top, width, conf)."""
    return {
        "text": [w[0] for w in words],
        "conf": [w[5] for w in words],
        "block_num": [1] * len(words),
        "par_num": [1] * len(words),
        "line_num": [w[1] for w in words],
        "left": [w[2] for w in words],
        "top": [w[3] for w in words],
        "width": [w[4] for w in words],
        "height": [10] * len(words),
    }


def test_rangee_plus_sure_sans_traits_retenue():
    # With rules, « Chambre 1 » was misread (« Crae 1 », 41 %); without, read at 93 %.
    primary = _data(
        [
            ("Matériau", 1, 46, 100, 40, 95),
            ("Localisation", 1, 200, 100, 50, 95),
            ("Plâtre", 2, 46, 130, 30, 90),
            ("Crae", 2, 200, 130, 30, 41),
            ("1", 2, 235, 130, 5, 60),
        ]
    )
    secondary = _data(
        [
            ("Materiau", 1, 46, 100, 40, 80),  # less sure here: the first reading stays
            ("Localisation", 1, 200, 100, 50, 80),
            ("Plâtre", 2, 46, 131, 30, 93),
            ("Chambre", 2, 200, 131, 35, 93),
            ("1", 2, 240, 131, 5, 93),
        ]
    )
    lines = render_best_rows(primary, secondary, 1.0).splitlines()
    assert lines[0].startswith("Matériau")
    assert "Chambre 1" in lines[1] and "Crae" not in lines[1]


def test_rangee_lue_seulement_sans_traits_ignoree():
    # The first reading decides what is on the page: a row only the third reading saw is dropped.
    primary = _data([("Conclusion", 1, 46, 100, 50, 95)])
    secondary = _data([("Conclusion", 1, 46, 100, 50, 96), ("ABSENCE", 2, 46, 300, 40, 99)])
    assert render_best_rows(primary, secondary, 1.0) == "Conclusion"


def test_rangee_jamais_melangee_mot_a_mot():
    primary = _data([("R01", 1, 46, 100, 15, 95), ("EXPOSÉ", 1, 300, 100, 40, 40)])
    secondary = _data([("RO1", 1, 46, 100, 15, 30), ("NON", 1, 280, 100, 18, 90)])
    # Means: primary 67.5 > secondary 60 → the whole primary row, never « R01 ... NON ».
    assert render_best_rows(primary, secondary, 1.0) == "R01 EXPOSÉ"


def test_traits_de_tableau_effaces_texte_garde():
    img = Image.new("L", (600, 300), 255)
    draw = ImageDraw.Draw(img)
    draw.line((20, 50, 580, 50), fill=0, width=2)  # horizontal rule
    draw.line((300, 20, 300, 280), fill=0, width=2)  # vertical rule
    draw.rectangle((40, 100, 60, 120), fill=0)  # glyph-sized blob: kept
    draw.rectangle((350, 100, 450, 130), fill=220)  # light header shading: whitened
    out = erase_rules(img)
    assert out.mode == "L" and out.size == img.size
    assert out.getpixel((150, 50)) == PAPER_LEVEL
    assert out.getpixel((300, 200)) == PAPER_LEVEL
    assert out.getpixel((50, 110)) == 0
    assert out.getpixel((400, 115)) == PAPER_LEVEL
