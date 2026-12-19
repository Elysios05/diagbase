"""Splitting a scanned bundle at deposit time: OCR of the top of each scanned page only (#118).

Without tesseract: the OCR is replaced by a fake that returns the head of each page, to check
which pages are read and how the text joins the splitting. With tesseract (fra): bundles of the
demo generator, scanned with ``diagbase.demo.scan``, are split and deposited for real.
"""

from __future__ import annotations

import io
import json
import random
import shutil
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pypdfium2 as pdfium
import pytest
from PIL import Image
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

from diagbase.demo.scan import scan_pdf
from diagbase.domaines.immobilier.demo.generator import generate
from diagbase.extraction import decoupage, pdftext
from diagbase.extraction.decoupage import (
    HEAD_FRACTION,
    decouper,
    decouper_pages,
    lire_pour_decoupage,
)
from diagbase.extraction.pdftext import extract_text, render_page_heads
from diagbase.pipeline.depot import deposit

TITRE_GAZ = "État de l'installation intérieure de gaz"
TITRE_TERMITES = "État relatif à la présence de termites"
CORPS = "Texte du rapport, données synthétiques pour la démonstration DiagBase."


def _pdf(pages: list[list[str] | None]) -> bytes:
    """A PDF whose pages carry the given lines (text layer), or nothing (``None``: a page
    without text layer, as a scan)."""
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    for lines in pages:
        y = 800.0
        for line in lines or []:
            c.drawString(60, y, line)
            y -= 16
        c.showPage()
    c.save()
    return buf.getvalue()


def _write(tmp_path: Path, pages: list[list[str] | None], name: str = "liasse.pdf") -> Path:
    path = tmp_path / name
    path.write_bytes(_pdf(pages))
    return path


@pytest.fixture
def fake_ocr(monkeypatch: pytest.MonkeyPatch) -> Iterator[list[str]]:
    """Pages read one after the other; each call returns the next text of the list."""
    monkeypatch.setenv("DIAGBASE_OCR_LECTURES_PARALLELES", "1")
    monkeypatch.setattr(decoupage, "ocr_available", lambda: True)
    texts: list[str] = []

    def fake(image: Image.Image, lang: str = "fra") -> str:
        return texts.pop(0)

    monkeypatch.setattr(decoupage, "ocr_head", fake)
    yield texts
    assert not texts, "every scanned page must be read"


def test_pdf_texte_lu_sans_ocr_comme_avant(tmp_path, monkeypatch):
    def no_ocr(*_args: Any, **_kwargs: Any) -> str:
        raise AssertionError("a text page is never read by OCR")

    monkeypatch.setattr(decoupage, "ocr_head", no_ocr)
    path = _write(tmp_path, [[TITRE_GAZ, CORPS], [TITRE_TERMITES, CORPS]])
    lecture = lire_pour_decoupage(path)
    assert lecture.pages_ocr == 0 and lecture.duree_ocr == 0
    assert lecture.nb_pages == 2
    # Exactly the split of #106 on the text layer.
    assert decouper_pages(lecture.pages) == decouper(extract_text(path, ocr_enabled=False))
    assert [s.type and s.type.value for s in decouper_pages(lecture.pages)] == ["GAZ", "TERMITES"]


def test_pages_scannees_lues_en_haut_seulement(tmp_path, fake_ocr):
    path = _write(tmp_path, [None, None, None])
    fake_ocr += [f"{TITRE_GAZ}\n{CORPS}", "Annexe - photographies", TITRE_TERMITES]
    lecture = lire_pour_decoupage(path)
    assert lecture.pages_ocr == 3 and lecture.duree_ocr > 0
    segments = decouper_pages(lecture.pages)
    assert [(s.type and s.type.value, s.page_debut, s.page_fin) for s in segments] == [
        ("GAZ", 1, 2),
        ("TERMITES", 3, 3),
    ]


def test_pdf_mixte_seules_les_pages_sans_texte_sont_lues(tmp_path, fake_ocr):
    path = _write(tmp_path, [[TITRE_GAZ, CORPS], None])
    fake_ocr.append(TITRE_TERMITES)
    lecture = lire_pour_decoupage(path)
    assert lecture.pages_ocr == 1
    assert [s.type and s.type.value for s in decouper_pages(lecture.pages)] == ["GAZ", "TERMITES"]


def test_sans_tesseract_ou_sans_ocr_la_liasse_reste_un_rapport(tmp_path, monkeypatch):
    path = _write(tmp_path, [None, None])
    monkeypatch.setattr(decoupage, "ocr_available", lambda: False)
    lecture = lire_pour_decoupage(path)
    assert lecture.pages_ocr == 0 and lecture.pages == ["", ""]
    assert len(decouper_pages(lecture.pages)) == 1
    monkeypatch.setattr(decoupage, "ocr_available", lambda: True)
    assert lire_pour_decoupage(path, ocr=False).pages_ocr == 0


def test_page_illisible_ne_bloque_pas_le_depot(tmp_path, monkeypatch):
    monkeypatch.setattr(decoupage, "ocr_available", lambda: True)

    def broken(image: Image.Image, lang: str = "fra") -> str:
        raise OSError("tesseract a planté")

    monkeypatch.setattr(decoupage, "ocr_head", broken)
    lecture = lire_pour_decoupage(_write(tmp_path, [None, None]))
    assert lecture.pages == ["", ""]
    assert lecture.alertes[-2:] == [
        "haut de la page 1 illisible par OCR",
        "haut de la page 2 illisible par OCR",
    ]
    assert len(decouper_pages(lecture.pages)) == 1  # one report, as before


def test_rendu_impossible_decoupe_sur_la_couche_texte(tmp_path, monkeypatch):
    monkeypatch.setattr(decoupage, "ocr_available", lambda: True)

    def broken(*_args: Any, **_kwargs: Any) -> list[Image.Image]:
        raise RuntimeError("rendu impossible")

    monkeypatch.setattr(decoupage, "render_page_heads", broken)
    lecture = lire_pour_decoupage(_write(tmp_path, [None, None]))
    assert lecture.pages_ocr == 0 and lecture.pages == ["", ""]
    assert "pages scannées illisibles : rendu impossible" in lecture.alertes


def test_lectures_en_parallele_dans_l_ordre_des_pages(tmp_path, monkeypatch):
    monkeypatch.setenv("DIAGBASE_OCR_LECTURES_PARALLELES", "3")
    monkeypatch.setattr(decoupage, "ocr_available", lambda: True)
    path = tmp_path / "liasse.pdf"
    # Pages of different heights: each band image tells its page apart.
    buf = io.BytesIO()
    c = canvas.Canvas(buf)
    heights = [700.0, 800.0, 900.0, 1000.0]
    for h in heights:
        c.setPageSize((595.0, h))
        c.showPage()
    c.save()
    path.write_bytes(buf.getvalue())
    titles = {round(h * HEAD_FRACTION * 2): t for h, t in zip(heights, "ABCD", strict=True)}

    def fake(image: Image.Image, lang: str = "fra") -> str:
        return titles[round(image.height * 72 / pdftext.OCR_DPI * 2)]

    monkeypatch.setattr(decoupage, "ocr_head", fake)
    assert lire_pour_decoupage(path).pages == ["A", "B", "C", "D"]


def test_seul_le_haut_de_la_page_est_rendu(tmp_path):
    path = _write(tmp_path, [None, None])
    images = render_page_heads(path, [1], fraction=0.25, dpi=72)
    assert len(images) == 1
    width, height = A4
    assert abs(images[0].width - width) <= 1  # whole width, a quarter of the height
    assert abs(images[0].height - height * 0.25) <= 1
    assert images[0].mode == "L"


def test_ocr_du_haut_sans_tesseract(monkeypatch):
    import pytesseract

    seen: dict[str, Any] = {}

    def fake(image: str, **kwargs: Any) -> dict[str, list[Any]]:
        seen.update(kwargs, image=image)
        assert Image.open(image).format == "TIFF"
        return {
            "text": ["ÉTAT", "DE", "GAZ"],
            "conf": [95, 94, 93],
            "block_num": [1, 1, 1],
            "par_num": [1, 1, 1],
            "line_num": [1, 1, 1],
            "left": [100, 300, 400],
            "width": [150, 60, 80],
            "top": [100, 100, 100],
            "height": [40, 40, 40],
        }

    monkeypatch.setattr(pytesseract, "image_to_data", fake)
    assert pdftext.ocr_head(Image.new("L", (800, 300), 255)) == "ÉTAT DE GAZ"
    assert seen["config"] == "--psm 4" and seen["lang"] == "fra"

    def timeout(image: str, **kwargs: Any) -> dict[str, list[Any]]:
        raise RuntimeError("Tesseract process timeout")

    monkeypatch.setattr(pytesseract, "image_to_data", timeout)
    assert pdftext.ocr_head(Image.new("L", (800, 300), 255)) == ""


def test_depot_d_une_liasse_scannee_sans_tesseract(session, settings, tmp_path, fake_ocr):
    content = _pdf([None, None, None])
    fake_ocr += [TITRE_GAZ, CORPS, TITRE_TERMITES]
    res = deposit(session, "liasse_scannee.pdf", content, "alice", settings)
    session.commit()
    assert res.action == "cree" and res.liasse is not None
    assert [(r.pages_liasse_debut, r.pages_liasse_fin) for r in res.rapports] == [(1, 2), (3, 3)]


# --- With tesseract: scanned bundles of the demo generator --------------------------------


def _tesseract_fra() -> bool:
    if shutil.which("tesseract") is None:
        return False
    try:
        import pytesseract

        return "fra" in pytesseract.get_languages()
    except Exception:
        return False


needs_tesseract = pytest.mark.skipif(not _tesseract_fra(), reason="tesseract (fra) absent")


@pytest.fixture(scope="module")
def scanned(tmp_path_factory: pytest.TempPathFactory) -> list[tuple[bytes, dict[str, Any]]]:
    """Scanned bundles: every diagnostic, cover page and contents page is an image."""
    out = tmp_path_factory.mktemp("liasses_scannees")
    generate(out, n=2, seed=7, n_liasses=6)
    entries = json.loads((out / "verite_liasses.json").read_text(encoding="utf-8"))
    rng = random.Random(7)
    return [(scan_pdf((out / "liasses" / e["fichier"]).read_bytes(), rng), e) for e in entries]


def _truth(entry: dict[str, Any]) -> list[tuple[str, int, int]]:
    return [(d["type_diagnostic"], d["page_debut"], d["page_fin"]) for d in entry["diagnostics"]]


@needs_tesseract
def test_liasses_scannees_du_generateur_bien_decoupees(scanned, tmp_path):
    assert {e["page_de_garde"] is not None for _, e in scanned} == {True, False}
    for content, entry in scanned:
        path = tmp_path / entry["fichier"]
        path.write_bytes(content)
        assert extract_text(path, ocr_enabled=False).texte.count("[page") == entry["nb_pages"]
        lecture = lire_pour_decoupage(path)
        assert lecture.pages_ocr == entry["nb_pages"]  # every page is a scan
        segments = decouper_pages(lecture.pages)
        assert [(s.type and s.type.value, s.page_debut, s.page_fin) for s in segments] == _truth(
            entry
        ), entry["fichier"]


@needs_tesseract
def test_depot_d_une_liasse_scannee(session, settings, scanned):
    content, entry = max(scanned, key=lambda x: len(x[1]["diagnostics"]))
    res = deposit(session, entry["fichier"], content, "alice", settings)
    session.commit()
    assert res.action == "cree" and res.liasse is not None
    assert res.nb_rapports == len(entry["diagnostics"])
    assert [(r.pages_liasse_debut, r.pages_liasse_fin) for r in res.rapports] == [
        (debut, fin) for _, debut, fin in _truth(entry)
    ]
    for rapport, (_, debut, fin) in zip(res.rapports, _truth(entry), strict=True):
        stored = pdfium.PdfDocument(Path(rapport.chemin_stockage).read_bytes())
        assert len(stored) == fin - debut + 1
        stored.close()


@needs_tesseract
def test_un_seul_diagnostic_scanne_reste_un_rapport(session, settings, scanned, tmp_path):
    content, entry = scanned[0]
    first = entry["diagnostics"][0]
    one = decoupage.extraire_pages(content, first["page_debut"], first["page_fin"])
    # One page: deposited as before, without any OCR at deposit time.
    res = deposit(session, "un_diagnostic.pdf", one, "alice", settings)
    assert res.nb_rapports == 1 and res.liasse is None
    # The same diagnostic followed by an annex page without title: still one report.
    annexe = scan_pdf(_pdf([["Annexe - photographies", "Photo 1 : Cuisine"]]), random.Random(1))
    doc = pdfium.PdfDocument(one)
    doc.import_pages(pdfium.PdfDocument(annexe))
    buf = io.BytesIO()
    doc.save(buf)
    doc.close()
    res = deposit(session, "diagnostic_et_annexe.pdf", buf.getvalue(), "alice", settings)
    session.commit()
    assert res.nb_rapports == 1 and res.liasse is None
