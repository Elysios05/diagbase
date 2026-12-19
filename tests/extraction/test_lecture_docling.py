"""Optional Docling reading of the scans (issue #108). Without the ``.[layout]`` extra, Docling
is replaced by fakes with its document API; tests on the real types are marked ``docling`` and
skipped when it is not installed. No network: the models are never downloaded by the tests."""

from __future__ import annotations

import importlib.util
import json
import os
import random
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pytest
from PIL import Image
from reportlab.pdfgen import canvas

from diagbase.config import Settings
from diagbase.extraction import lecture_docling, mesure_lecture, pdftext, service
from diagbase.extraction.lecture_docling import items_to_page
from diagbase.extraction.localisation import localiser

# --- Fakes of the Docling document API (docling_core.types.doc) ----------------------------


@dataclass
class _TopLeft:
    l: float  # noqa: E741 - Docling's name
    t: float
    r: float
    b: float


@dataclass
class _BBox:
    """Bottom-left origin, as Docling gives PDF boxes."""

    l: float  # noqa: E741
    t: float
    r: float
    b: float

    def to_top_left_origin(self, page_height: float) -> _TopLeft:
        return _TopLeft(self.l, page_height - self.t, self.r, page_height - self.b)


@dataclass
class _Prov:
    bbox: _BBox


@dataclass
class _Text:
    text: str
    prov: list[_Prov] = field(default_factory=list)


@dataclass
class _Cell:
    text: str
    start_row_offset_idx: int
    start_col_offset_idx: int
    bbox: _BBox | None = None


@dataclass
class _Data:
    grid: list[list[_Cell]]


@dataclass
class _Table:
    data: _Data


@dataclass
class _Picture:
    prov: list[_Prov] = field(default_factory=list)


H = 842.0


def _items() -> list[tuple[Any, int]]:
    head = [
        _Cell("Code", 0, 0, _BBox(50, H - 300, 90, H - 310)),
        _Cell("Libellé", 0, 1, _BBox(100, H - 300, 300, H - 310)),
        _Cell("Résultat", 0, 2, _BBox(320, H - 300, 380, H - 310)),
    ]
    g01 = _Cell("G01", 1, 0, _BBox(50, H - 315, 80, H - 325))
    row1 = [g01, _Cell("Robinet  de\ncoupure", 1, 1, _BBox(100, H - 315, 200, H - 325))]
    row1.append(_Cell("Conforme", 1, 2, _BBox(320, H - 315, 370, H - 325)))
    note = _Cell("Note sur deux colonnes", 2, 1, None)
    row2 = [g01, note, note]  # G01 spans two rows, the note two columns (no box)
    return [
        (_Text("Diagnostic gaz", [_Prov(_BBox(50, H - 40, 200, H - 55))]), 1),
        (_Picture(), 1),
        (_Text("Commune : Valbourg", [_Prov(_BBox(50, H - 100, 250, H - 112))]), 1),
        (_Text("sans boîte"), 1),
        (_Table(_Data([head, row1, row2])), 1),
    ]


def test_items_to_page_texte_et_mots():
    text, page = items_to_page(_items(), 595.0, H)
    assert text.splitlines() == [
        "Diagnostic gaz",
        "Commune : Valbourg",
        "sans boîte",
        "Code | Libellé | Résultat",
        "G01 | Robinet de coupure | Conforme",
        " | Note sur deux colonnes",  # row span: empty cell, column span: written once
    ]
    assert page["largeur"] == 595.0 and page["hauteur"] == H and page["ocr"] is True
    mots = page["mots"]
    # One box per paragraph or cell (top-left origin); none for items without a box.
    assert mots[0] == ["Diagnostic gaz", 50.0, 40.0, 200.0, 55.0]
    assert [m[0] for m in mots].count("G01") == 1
    assert "sans boîte" not in [m[0] for m in mots]
    assert "Note sur deux colonnes" not in [m[0] for m in mots]
    assert ["Robinet de coupure", 100.0, 315.0, 200.0, 325.0] in mots


def test_valeurs_localisees_dans_leur_cellule():
    _text, page = items_to_page(_items(), 595.0, H)
    zones = localiser([page], {"bien": {"commune": "Valbourg"}})
    (zone,) = zones["bien.commune"]
    assert zone["page"] == 1
    # Inside the paragraph « Commune : Valbourg », cut in proportion of the characters.
    assert zone["x0"] > 50 and zone["x1"] <= 250 and 100 <= zone["top"] < zone["bottom"] <= 112


# --- Setting and choice of the reading --------------------------------------------------


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        (None, "tesseract"),
        ("", "tesseract"),
        ("docling", "docling"),
        (" Meilleure ", "meilleure"),
        ("easyocr", "tesseract"),
    ],
)
def test_reglage_lecture_scan(monkeypatch, raw, expected):
    if raw is None:
        monkeypatch.delenv("DIAGBASE_LECTURE_SCAN", raising=False)
    else:
        monkeypatch.setenv("DIAGBASE_LECTURE_SCAN", raw)
    assert pdftext.scan_reading() == expected


TESS = ("Commune : Valbourg", {"mots": ["tesseract"]})
DOCL = ("Commune : Valbourg\nCode | Résultat\nG01 | Conforme", {"mots": ["docling"]})


@pytest.fixture
def lectures(monkeypatch) -> list[str]:
    """Fake readers; the list records which ones ran."""
    calls: list[str] = []

    def fake_ocr(path: Path, index: int, lang: str) -> tuple[str, dict[str, Any]]:
        calls.append("tesseract")
        return TESS

    def fake_docling(path: Path, index: int, lang: str = "fra") -> tuple[str, dict[str, Any]]:
        calls.append("docling")
        return DOCL

    monkeypatch.setattr(pdftext, "_ocr_page", fake_ocr)
    monkeypatch.setattr(lecture_docling, "read_page", fake_docling)
    monkeypatch.setattr(lecture_docling, "docling_available", lambda: True)
    return calls


def test_lecture_tesseract_par_defaut_sans_docling(lectures):
    assert pdftext._read_scanned_page(Path("x.pdf"), 0, "fra", "tesseract") == TESS
    assert lectures == ["tesseract"]


def test_lecture_docling(lectures):
    assert pdftext._read_scanned_page(Path("x.pdf"), 0, "fra", "docling") == DOCL
    assert lectures == ["docling"]


def test_docling_absent_ou_en_echec_repli_tesseract(lectures, monkeypatch, caplog):
    before = pdftext.readings_used.copy()
    monkeypatch.setattr(lecture_docling, "docling_available", lambda: False)
    assert pdftext._read_scanned_page(Path("x.pdf"), 0, "fra", "docling") == TESS
    assert "not installed" in caplog.text

    def broken(path: Path, index: int, lang: str = "fra") -> tuple[str, dict[str, Any]]:
        raise RuntimeError("models missing")

    monkeypatch.setattr(lecture_docling, "docling_available", lambda: True)
    monkeypatch.setattr(lecture_docling, "read_page", broken)
    assert pdftext._read_scanned_page(Path("x.pdf"), 0, "fra", "meilleure") == TESS
    assert "Docling reading of page 1 failed" in caplog.text
    assert pdftext.readings_used - before == {"repli": 2}


def test_meilleure_lecture_page_par_page(lectures, monkeypatch):
    before = pdftext.readings_used.copy()
    # Docling gives a table row more than tesseract: kept.
    assert pdftext._read_scanned_page(Path("x.pdf"), 0, "fra", "meilleure") == DOCL
    assert sorted(lectures) == ["docling", "tesseract"]
    # Tie: tesseract, the measured reading.
    monkeypatch.setattr(lecture_docling, "read_page", lambda *a, **k: ("Commune : X", {}))
    assert pdftext._read_scanned_page(Path("x.pdf"), 0, "fra", "meilleure") == TESS
    assert pdftext.readings_used - before == {"docling": 1, "tesseract": 1}
    assert pdftext.readings_used - before == {"docling": 1, "tesseract": 1}


def test_score_d_une_lecture():
    assert pdftext.reading_score("") == 0
    assert pdftext.reading_score(DOCL[0]) > pdftext.reading_score(TESS[0])


def _scan_pdf(path: Path) -> Path:
    """A one-page PDF without text layer (a drawing only)."""
    c = canvas.Canvas(str(path), pagesize=(595, 842))
    c.rect(100, 100, 200, 50, fill=1)
    c.showPage()
    c.save()
    return path


def test_extract_text_lit_le_scan_avec_docling(tmp_path, lectures, monkeypatch):
    monkeypatch.setattr(pdftext, "ocr_available", lambda: True)
    monkeypatch.setenv("DIAGBASE_LECTURE_SCAN", "docling")
    pdf = pdftext.extract_text(_scan_pdf(tmp_path / "scan.pdf"))
    assert lectures == ["docling"]
    assert pdf.ocr_utilise and DOCL[0] in pdf.texte
    assert pdf.pages == [DOCL[1]]
    assert pdf.alertes == ["texte obtenu par OCR : valeurs à vérifier"]  # nothing added


def test_cache_du_texte_propre_a_chaque_lecture(tmp_path, lectures, monkeypatch):
    monkeypatch.setattr(pdftext, "ocr_available", lambda: True)
    path = _scan_pdf(tmp_path / "scan.pdf")
    settings = Settings(data_dir=tmp_path / "var")
    monkeypatch.delenv("DIAGBASE_LECTURE_SCAN", raising=False)
    assert TESS[0] in service.cached_text(path, settings).texte
    monkeypatch.setenv("DIAGBASE_LECTURE_SCAN", "docling")
    assert DOCL[0] in service.cached_text(path, settings).texte  # not the tesseract cache
    assert sorted(p.name for p in tmp_path.glob("scan.pdf.texte.*")) == [
        "scan.pdf.texte.ocr-fra-docling.json",
        "scan.pdf.texte.ocr-fra.json",  # name unchanged for the default reading
    ]


# --- Measurement tool --------------------------------------------------------------------


@pytest.mark.parametrize("kind", mesure_lecture.DEGRADATIONS)
def test_degradations_deterministes(kind):
    img = Image.new("L", (300, 400), 255)
    for x in range(50, 250):
        img.putpixel((x, 200), 0)
    a = mesure_lecture.degrade_image(img, kind, random.Random(3))
    b = mesure_lecture.degrade_image(img, kind, random.Random(3))
    assert a.size == img.size and a.tobytes() == b.tobytes() and a.tobytes() != img.tobytes()


def test_degradation_inconnue():
    with pytest.raises(ValueError):
        mesure_lecture.degrade_image(Image.new("L", (10, 10)), "pluie", random.Random(0))


def test_jeu_degrade(tmp_path):
    src = tmp_path / "src"
    src.mkdir()
    entries = [{"fichier": f"r{i}.pdf", "scanne": True} for i in range(4)]
    for e in entries:
        _scan_pdf(src / e["fichier"])
    out = mesure_lecture.degraded_set(src, entries, tmp_path / "deg", seed=1)
    assert [e["degradation"] for e in out] == [*mesure_lecture.DEGRADATIONS, "rotation"]
    assert all((tmp_path / "deg" / e["fichier"]).read_bytes().startswith(b"%PDF") for e in out)
    assert not pdftext._text_layer(tmp_path / "deg" / "r0.pdf")[0][0].strip()


def test_mesure_sur_un_petit_jeu(tmp_path, monkeypatch):
    from diagbase.domaines.immobilier.demo.generator import generate

    generate(tmp_path / "jeu", n=4, seed=5)
    verite = json.loads((tmp_path / "jeu" / "verite_terrain.json").read_text(encoding="utf-8"))
    entries = [e for e in verite if not e["scanne"]][:2]  # text PDFs: no OCR needed here
    res = mesure_lecture.measure(tmp_path / "jeu" / "pdf", entries, "tesseract", tmp_path / "m")
    assert res.erreur is None and res.documents == 2 and res.pages >= 2
    assert res.champs > 0 and res.champs_exacts == res.champs and not res.verdicts_faux
    assert 0 < res.valeurs_localisees <= res.valeurs
    assert res.lectures_retenues == {}  # no scanned page
    assert "DIAGBASE_LECTURE_SCAN" not in os.environ

    monkeypatch.setattr(lecture_docling, "docling_available", lambda: False)
    absent = mesure_lecture.measure(tmp_path / "jeu" / "pdf", entries, "docling", tmp_path / "m")
    assert absent.erreur and "non installé" in absent.erreur

    def no_models(lang: str) -> None:
        raise OSError("huggingface.co injoignable")

    monkeypatch.setattr(lecture_docling, "docling_available", lambda: True)
    monkeypatch.setattr(lecture_docling, "_converter", no_models)
    broken = mesure_lecture.measure(tmp_path / "jeu" / "pdf", entries, "docling", tmp_path / "m")
    assert broken.erreur and "injoignable" in broken.erreur

    report = mesure_lecture.to_markdown({"Jeu": [res, absent]})
    assert "| tesseract | 2 (" in report and "non mesurée : Docling non installé" in report


def test_mesure_compte_le_premier_chargement(tmp_path, monkeypatch):
    monkeypatch.setattr(lecture_docling, "docling_available", lambda: True)
    monkeypatch.setattr(lecture_docling, "_converter", lambda lang: object())
    res = mesure_lecture.measure(tmp_path, [], "docling", tmp_path / "m")
    assert res.erreur is None and res.premier_chargement is not None
    res.verdicts_faux = ["inversé : r.pdf resultat.x"]
    report = mesure_lecture.to_markdown({"Jeu": [res]})
    assert "| docling | 0 (0) |" in report and "- docling — inversé" in report


# --- Real Docling (extra .[layout]) -------------------------------------------------------

needs_docling_core = pytest.mark.skipif(
    importlib.util.find_spec("docling_core") is None, reason="extra .[layout] absent"
)


@pytest.mark.docling
@needs_docling_core
def test_vrais_types_docling():
    """The fakes above behave as the real Docling document."""
    from docling_core.types.doc import (
        BoundingBox,
        ContentLayer,
        CoordOrigin,
        DocItemLabel,
        DoclingDocument,
        ProvenanceItem,
        Size,
        TableCell,
        TableData,
    )

    doc = DoclingDocument(name="scan")
    doc.add_page(page_no=1, size=Size(width=595, height=H))

    def prov(l: float, t: float, r: float, b: float) -> ProvenanceItem:  # noqa: E741
        bbox = BoundingBox(l=l, t=t, r=r, b=b, coord_origin=CoordOrigin.BOTTOMLEFT)
        return ProvenanceItem(page_no=1, bbox=bbox, charspan=(0, 0))

    doc.add_text(DocItemLabel.PAGE_HEADER, "Cabinet fictif", prov=prov(50, H - 20, 150, H - 30))
    doc.add_text(DocItemLabel.TEXT, "Commune : Valbourg", prov=prov(50, H - 100, 250, H - 112))
    cells = [
        TableCell(
            text=t,
            start_row_offset_idx=r,
            end_row_offset_idx=r + 1,
            start_col_offset_idx=c,
            end_col_offset_idx=c + 1,
            bbox=BoundingBox(
                l=50 + 100 * c, t=300 + 15 * r, r=140 + 100 * c, b=310 + 15 * r
            ),  # table cells: top-left origin
        )
        for r, row in enumerate([["Code", "Résultat"], ["G01", "Conforme"]])
        for c, t in enumerate(row)
    ]
    table = TableData(table_cells=cells, num_rows=2, num_cols=2)
    doc.add_table(data=table, prov=prov(50, 500, 300, 470))
    items = doc.iterate_items(
        included_content_layers={ContentLayer.BODY, ContentLayer.FURNITURE},
        traverse_pictures=True,
    )
    text, page = items_to_page(items, 595, H)
    assert text.splitlines() == [
        "Cabinet fictif",
        "Commune : Valbourg",
        "Code | Résultat",
        "G01 | Conforme",
    ]
    assert page["mots"][1] == ["Commune : Valbourg", 50.0, 100.0, 250.0, 112.0]
    assert ["G01", 50.0, 315.0, 140.0, 325.0] in page["mots"]


@pytest.mark.docling
@pytest.mark.skipif(
    not lecture_docling.docling_available() or os.environ.get("DIAGBASE_TEST_DOCLING") != "1",
    reason="Docling réel : extra .[layout], modèles déjà téléchargés et DIAGBASE_TEST_DOCLING=1",
)
def test_docling_reel_lit_un_scan(tmp_path):  # pragma: no cover - needs the models
    from diagbase.domaines.immobilier.demo.generator import generate

    generate(tmp_path / "jeu", n=40, seed=42)
    verite = json.loads((tmp_path / "jeu" / "verite_terrain.json").read_text(encoding="utf-8"))
    scan = next(e for e in verite if e["scanne"])
    text, page = lecture_docling.read_page(tmp_path / "jeu" / "pdf" / scan["fichier"], 0)
    assert len(text) > 200 and page["mots"]
