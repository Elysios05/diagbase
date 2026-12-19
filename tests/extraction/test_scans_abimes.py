"""Damaged scans (issue #123): no inverted or invented verdict.

1. At the source: pages rotated by more than ~1.5 degrees are straightened before OCR (the
   verdict at the right of a row was read level with the next row's code).
2. Safety net: a doubtful row leaves its verdict empty with the « verdict illisible » alert,
   so that the report goes to review (code read with a doubled glyph, same code read twice
   with different verdicts, several digits for a one-digit level).

The frozen texts of ``data/ocr_scans_abimes.json`` are tesseract outputs of synthetic scans
damaged by ``mesure_lecture.degrade_scan`` (graine 42 and 2), read before the fix: no
tesseract needed. One test reads a damaged scan for real (skipped without tesseract fra)."""

from __future__ import annotations

import json
import random
import shutil
from pathlib import Path

import pytest
from PIL import Image, ImageDraw

from diagbase.domaines.immobilier import extraction as h
from diagbase.domaines.immobilier.types import TypeDiagnostic
from diagbase.extraction import pdftext
from diagbase.extraction.pdftext import Word, deskew, estimate_skew, unrotate_words

DATA = json.loads(
    (Path(__file__).parent / "data" / "ocr_scans_abimes.json").read_text(encoding="utf-8")
)


def _alerts(payload: dict) -> list[str]:
    return [a for a in payload["alertes"] if a.startswith(h.UNREADABLE_VERDICT)]


# --- 1. Straightening --------------------------------------------------------------------


def _lined_page(angle: float = 0.0) -> Image.Image:
    """Grey page with text-like lines (short dark bars), rotated by ``angle``."""
    img = Image.new("L", (1240, 1754), 255)
    draw = ImageDraw.Draw(img)
    rng = random.Random(0)
    for y in range(150, 1600, 40):
        x = 100
        while x < 1100:
            w = rng.randrange(20, 90)
            draw.rectangle((x, y, x + w, y + 14), fill=20)
            x += w + rng.randrange(10, 30)
    return img.rotate(angle, resample=Image.Resampling.BICUBIC, fillcolor=255)


@pytest.mark.parametrize("angle", [-3.2, 2.5, 4.0])
def test_inclinaison_forte_mesuree(angle):
    assert estimate_skew(_lined_page(angle)) == pytest.approx(-angle, abs=0.3)


def test_page_droite_ou_peu_inclinee_laissee_telle_quelle():
    for angle in (0.0, 0.8, -0.9):
        page = _lined_page(angle)
        out, applied = deskew(page)
        assert out is page and applied == 0.0
    assert estimate_skew(Image.new("L", (600, 800), 255)) == 0.0  # blank page


def test_page_redressee():
    out, applied = deskew(_lined_page(3.0))
    assert applied == pytest.approx(-3.0, abs=0.3)
    assert abs(estimate_skew(out)) < 0.75


def test_positions_remises_sur_la_page_d_origine():
    img = Image.new("L", (1000, 800), 255)
    ImageDraw.Draw(img).rectangle((800, 100, 804, 104), fill=0)
    rotated = img.rotate(3, resample=Image.Resampling.NEAREST, fillcolor=255)
    box = Image.eval(rotated, lambda p: 255 - p).getbbox()
    assert box is not None
    word = Word("x", box[0], box[1], box[2], 90, box[3])
    back = unrotate_words([[word]], 3, 1000, 800)[0][0]
    assert back.x0 == pytest.approx(800, abs=2) and back.top == pytest.approx(100, abs=2)
    assert back.text == "x" and back.conf == 90
    assert unrotate_words([[word]], 0.0, 1000, 800)[0][0] is word


# --- 2. Doubtful rows: verdict emptied, alert raised -------------------------------------


def test_code_a_trois_chiffres_ambigu_illisible():
    assert h.normalize_code("EOl1", "E") is None  # E01 or E11: never guessed
    assert h.normalize_code("Go01", "G") == "G01"  # same answer whichever glyph is extra
    assert h.normalize_code("R0O2", "R") == "R02"
    assert h.normalize_code("R07", "R") == "R07"


def test_point_au_code_douteux_part_en_revue_sans_etre_invente():
    case = DATA["basse_resolution_code_douteux"]
    out = h.extract(case["texte"], TypeDiagnostic(case["type"]), ocr=True)
    codes = [p["code"] for p in out["resultat"]["points_controle"]]
    assert "E11" not in codes and "E01" not in codes
    assert _alerts(out) == [
        "verdict illisible : resultat.points_controle[illisible].resultat "
        "(lu « EOl1 Appareil général de commande et de protection NON VÉRIFIABLE »)"
    ]


def test_lectures_contradictoires_videes():
    case = DATA["rotation_lignes_decalees"]
    out = h.extract(case["texte"], TypeDiagnostic(case["type"]), ocr=True)
    res = out["resultat"]
    r06 = [r for r in res["risques"] if r["code"] == "R06"]
    assert len(r06) == 1 and r06[0]["exposition"] is None
    assert res["potentiel_radon"] is None  # « 2 ‘ 3 » on the scan
    assert set(_alerts(out)) == {
        "verdict illisible : resultat.risques[R06].exposition (lu « ABSENCE / PRESENCE »)",
        "verdict illisible : resultat.potentiel_radon (lu « 2 ' 3 »)",
    }


def test_doublon_de_meme_verdict_fusionne_sans_alerte():
    res = {
        "risques": [
            {"code": "R01", "libelle": None, "exposition": "ABSENCE"},
            {"code": "R01", "libelle": "Inondation", "exposition": "ABSENCE"},
            {"code": None, "libelle": None, "exposition": None},
        ]
    }
    assert h.clear_contradictions(res) == []
    assert res["risques"] == [
        {"code": "R01", "libelle": "Inondation", "exposition": "ABSENCE"},
        {"code": None, "libelle": None, "exposition": None},
    ]


def test_niveau_a_plusieurs_chiffres_seulement_sur_scan():
    texte = "ÉTAT DES RISQUES ET POLLUTIONS\nZone de sismicité 4 5\nPotentiel radon 2\n"
    scan = h.extract(texte, TypeDiagnostic.ERP, ocr=True)
    assert scan["resultat"]["zone_sismicite"] is None
    assert scan["resultat"]["potentiel_radon"] == 2
    assert _alerts(scan) == ["verdict illisible : resultat.zone_sismicite (lu « 4 5 »)"]
    texte_pdf = h.extract(texte, TypeDiagnostic.ERP, ocr=False)
    assert texte_pdf["resultat"]["zone_sismicite"] == 4 and not _alerts(texte_pdf)


def test_negation_collee_a_la_ponctuation_lue():
    case = DATA["bruit_negation_collee"]
    out = h.extract(case["texte"], TypeDiagnostic(case["type"]), ocr=True)
    risques = {r["code"]: r["exposition"] for r in out["resultat"]["risques"]}
    assert risques["R03"] == risques["R05"] == "ABSENCE"  # « “NON EXPOSÉ », « NON -EXPOSÉ »
    # « "RO2. Mouvement de terrain » (its verdict was read on the line above): kept, empty,
    # and sent to review (#126).
    assert risques["R02"] is None and set(risques) == {"R02", "R03", "R05"}
    assert "verdict illisible : resultat.risques[R02].exposition" in out["alertes"]
    ligne = "R04 | Séisme | NON EXPOSÉ"
    assert h._erp_line(ligne, [])["exposition"] == "ABSENCE"  # type: ignore[index]
    assert h._erp_line("R04 | Séisme | EXPOSÉ", [])["exposition"] == "PRESENCE"  # type: ignore[index]


# --- 3. A damaged scan read for real -------------------------------------------------------


def _tesseract_fra() -> bool:
    if shutil.which("tesseract") is None:
        return False
    try:
        import pytesseract

        return "fra" in pytesseract.get_languages()
    except Exception:
        return False


@pytest.mark.skipif(not _tesseract_fra(), reason="tesseract (fra) absent")
def test_scan_penche_lu_sans_verdict_faux(tmp_path):
    """Graine 42, rapport_0091 rotated as in the damaged set: R06 was read « NON EXPOSÉ »."""
    from diagbase.domaines.immobilier.demo.generator import generate
    from diagbase.extraction.mesure_lecture import degrade_scan
    from diagbase.extraction.verdicts import VerdictTally, audit_verdicts

    generate(tmp_path, n=200, seed=42, docx_ratio=0)
    verite = json.loads((tmp_path / "verite_terrain.json").read_text(encoding="utf-8"))
    entry = next(e for e in verite if e["fichier"] == "rapport_0091.pdf")
    assert entry["scanne"]

    class Fixed(random.Random):
        def choice(self, seq):  # type: ignore[no-untyped-def, override]
            return seq[1]

        def uniform(self, a, b):  # type: ignore[no-untyped-def, override]
            return 2.6

    target = tmp_path / "penche.pdf"
    degrade_scan(tmp_path / "pdf" / entry["fichier"], target, "rotation", Fixed())
    texte, page = pdftext._ocr_page(target, 0, "fra")
    out = h.extract(texte, TypeDiagnostic.ERP, ocr=True)
    tally = VerdictTally()
    audit_verdicts(entry["fichier"], entry["attendu"], out, tally)
    assert not tally.faux
    risques = {r["code"]: r["exposition"] for r in out["resultat"]["risques"]}
    assert risques.get("R06") == "PRESENCE"
    # Word boxes are on the page as it is in the PDF (inside it, not on the straightened copy).
    assert all(0 <= m[1] <= page["largeur"] and 0 <= m[2] <= page["hauteur"] for m in page["mots"])


def test_mesure_des_scans_abimes_par_jeu(tmp_path, monkeypatch):
    from diagbase.extraction import mesure_lecture

    seen: list[tuple[list[str], str]] = []

    def fake_degrade(source, target, kind, rng):  # type: ignore[no-untyped-def]
        target.write_bytes(b"%PDF")
        return 1

    def fake_measure(pdf_dir, entries, reading, work):  # type: ignore[no-untyped-def]
        seen.append(([e["fichier"] for e in entries], reading))
        return mesure_lecture.ReadingResult(reading, documents=len(entries))

    monkeypatch.setattr(mesure_lecture, "degrade_scan", fake_degrade)
    monkeypatch.setattr(mesure_lecture, "measure", fake_measure)
    verite = [{"fichier": f"r{i}.pdf", "scanne": i != 1, "attendu": {}} for i in range(6)]
    out = mesure_lecture.measure_damaged_scans(tmp_path, verite, tmp_path / "w", 7, max_scans=4)
    assert list(out) == list(mesure_lecture.DEGRADATIONS)
    assert seen == [
        (["r0.pdf", "r4.pdf"], "tesseract"),
        (["r2.pdf"], "tesseract"),
        (["r3.pdf"], "tesseract"),
    ]
