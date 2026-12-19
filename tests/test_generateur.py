from __future__ import annotations

import csv
import json
import shutil
from collections import Counter
from pathlib import Path
from typing import Any

import pdfplumber
import pytest

from diagbase.demo.pdf import fr_num
from diagbase.domaines.immobilier.demo.generator import (
    BIENS_COLUMNS,
    DIAG_COLUMNS,
    generate,
    ground_truth,
)
from diagbase.domaines.immobilier.types import DPE_ENERGIE_SEUILS, DPE_GES_SEUILS, classe_from_value
from diagbase.extraction.schemas import parse_extraction

N = 12


@pytest.fixture(scope="module")
def demo(tmp_path_factory: pytest.TempPathFactory) -> Path:
    out = tmp_path_factory.mktemp("demo")
    generate(out, n=N, seed=42)
    return out


def _truth(out: Path) -> list[dict[str, Any]]:
    return json.loads((out / "verite_terrain.json").read_text(encoding="utf-8"))


def _text(pdf: Path) -> str:
    with pdfplumber.open(pdf) as doc:
        return " ".join(" ".join(p.extract_text() or "" for p in doc.pages).split())


def test_nombre_de_fichiers(demo: Path) -> None:
    pdfs = sorted((demo / "pdf").glob("*.pdf"))
    assert len(pdfs) == N
    assert [e["fichier"] for e in _truth(demo)] == [p.name for p in pdfs]


def test_determinisme(demo: Path, tmp_path: Path) -> None:
    generate(tmp_path, n=N, seed=42)
    assert (tmp_path / "verite_terrain.json").read_bytes() == (
        demo / "verite_terrain.json"
    ).read_bytes()
    for name in ("biens.csv", "diagnostiqueurs.csv", "fautes_reference.json"):
        assert (tmp_path / "reference" / name).read_bytes() == (
            demo / "reference" / name
        ).read_bytes()
    for pdf in (demo / "pdf").glob("*.pdf"):
        assert (tmp_path / "pdf" / pdf.name).read_bytes() == pdf.read_bytes()


def test_graine_differente(demo: Path, tmp_path: Path) -> None:
    generate(tmp_path, n=N, seed=7)
    assert (tmp_path / "verite_terrain.json").read_bytes() != (
        demo / "verite_terrain.json"
    ).read_bytes()


def test_verite_terrain_valide_par_schema(demo: Path) -> None:
    for entry in _truth(demo):
        assert set(entry) >= {"fichier", "cabinet", "scanne", "erreurs", "attendu", "canonique"}
        for key in ("attendu", "canonique"):
            payload = {**entry[key], "niveau_confiance": 1, "extrait_justificatif": "x"}
            parsed = parse_extraction(payload)
            assert parsed.type_diagnostic == entry["attendu"]["type_diagnostic"]  # type: ignore[attr-defined]
        assert "niveau_confiance" not in entry["attendu"]


def test_csv_reference_lisibles(demo: Path) -> None:
    with (demo / "reference" / "biens.csv").open(encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        assert reader.fieldnames == BIENS_COLUMNS
        biens = list(reader)
    with (demo / "reference" / "diagnostiqueurs.csv").open(encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        assert reader.fieldnames == DIAG_COLUMNS
        diags = list(reader)
    assert 100 <= len(biens) <= 130
    assert len({b["ref_bien"] for b in biens}) == len(biens)
    assert 8 <= len(diags) <= 12
    fautes = json.loads((demo / "reference" / "fautes_reference.json").read_text("utf-8"))
    refs = {b["ref_bien"] for b in biens}
    assert fautes["biens_absents"] and not refs & set(fautes["biens_absents"])
    assert fautes["diagnostiqueurs"] and fautes["biens"]


def test_scanne_et_erreurs_presents(demo: Path) -> None:
    truth = _truth(demo)
    assert any(e["scanne"] for e in truth)
    assert any(e["erreurs"] for e in truth)
    for e in truth:
        if e["scanne"]:
            assert _text(demo / "pdf" / e["fichier"]) == ""  # no text layer


def test_texte_pdf_contient_valeurs_attendues(demo: Path) -> None:
    checked = 0
    for e in _truth(demo):
        if e["scanne"]:
            continue
        text = _text(demo / "pdf" / e["fichier"])
        a = e["attendu"]
        b, d, r = a["bien"], a["diagnostiqueur"], a["resultat"]
        values = [
            b["adresse"],
            b["code_postal"],
            b["ville"],
            b["lot"],
            b["reference_cadastrale"],
            f"{fr_num(b['surface']['valeur'])} {b['surface']['unite']}",
            d["raison_sociale"],
            d["nom_operateur"],
            d["numero_certification"],
            d["organisme_certificateur"],
        ]
        if a["type_diagnostic"] == "DPE":
            for f in ("consommation_energie", "emissions_ges"):
                values.append(f"{fr_num(r[f]['valeur'])} {r[f]['unite']}")
        elif a["type_diagnostic"] == "PLOMB":
            m = r["concentration_max"]
            values.append(f"{fr_num(m['valeur'])} {m['unite']}")
        elif a["type_diagnostic"] == "AMIANTE":
            values += [m["materiau"] for m in r["materiaux"]]
        elif a["type_diagnostic"] == "ERP":
            values += [x["libelle"] for x in r["risques"]]
        elif a["type_diagnostic"] == "CARREZ":
            m = r["surface_carrez"]
            values.append(f"{fr_num(m['valeur'])} {m['unite']}")
        elif a["type_diagnostic"] == "TERMITES":
            values.append("termites")
        else:
            values += [p["code"] + " " for p in r["points_controle"]]
            values += [p["libelle"] for p in r["points_controle"]]
        for v in values:
            if v is not None:
                assert v in text, (e["fichier"], v)
        assert "Document fictif" in text
        checked += 1
    assert checked > 0


def test_coherence_classes_dpe(demo: Path) -> None:
    for e in _truth(demo):
        c = e["canonique"]
        if c["type_diagnostic"] != "DPE":
            continue
        r = c["resultat"]
        assert r["consommation_energie"]["unite"] == "kWh/m²/an"
        assert r["classe_energie"] == classe_from_value(
            r["consommation_energie"]["valeur"], DPE_ENERGIE_SEUILS
        )
        assert r["classe_ges"] == classe_from_value(r["emissions_ges"]["valeur"], DPE_GES_SEUILS)


@pytest.mark.skipif(shutil.which("tesseract") is None, reason="tesseract absent")
def test_ocr_scanne_lisible(demo: Path) -> None:
    pdfium = pytest.importorskip("pypdfium2")
    pytesseract = pytest.importorskip("pytesseract")
    if "fra" not in pytesseract.get_languages():
        pytest.skip("langue fra absente")
    # Dotted-leader forms (Ventelune) are a known weak spot of the default OCR mode.
    entry = next((e for e in _truth(demo) if e["scanne"] and "Ventelune" not in e["cabinet"]), None)
    if entry is None:
        pytest.skip("aucun scan hors formulaire à pointillés dans ce petit lot")
    doc = pdfium.PdfDocument(str(demo / "pdf" / entry["fichier"]))
    try:
        img = doc[0].render(scale=300 / 72).to_pil()
    finally:
        doc.close()
    text = " ".join(pytesseract.image_to_string(img, lang="fra").split())
    a = entry["attendu"]
    for v in (a["bien"]["adresse"], a["bien"]["code_postal"], a["diagnostiqueur"]["nom_operateur"]):
        assert v in text


def test_verite_terrain_identique_sans_rendu(demo: Path) -> None:
    assert ground_truth(N, 42) == _truth(demo)


def test_lot_complet_seed_42() -> None:
    """Full demo batch (truth only, no rendering): every error family, re-uploads, shares."""
    truth = ground_truth(200, 42)
    assert len(truth) == 200
    for e in truth:
        parse_extraction({**e["attendu"], "niveau_confiance": 1, "extrait_justificatif": "x"})
    types = Counter(e["attendu"]["type_diagnostic"] for e in truth)
    assert set(types) == {
        "DPE",
        "AMIANTE",
        "PLOMB",
        "ELECTRICITE",
        "GAZ",
        "TERMITES",
        "ERP",
        "CARREZ",
    }
    assert max(types.values()) - min(types.values()) <= 10
    assert len({e["cabinet"] for e in truth}) == 4
    assert 15 <= sum(e["scanne"] for e in truth) <= 25
    assert 0.2 <= sum(bool(e["erreurs"]) for e in truth) / 200 <= 0.4
    assert sum(c.startswith("reversement:") for e in truth for c in e["erreurs"]) == 4
    codes = {c.split(":", 1)[0] for e in truth for c in e["erreurs"]}
    assert {
        "alias_raison_sociale",
        "alias_ville",
        "bien_absent_reference",
        "champ_manquant",
        "classe_incoherente",
        "unite_non_canonique",
        "reversement",
    } <= codes
    by_name = {e["fichier"]: e for e in truth}
    for e in truth:
        for c in e["erreurs"]:
            if c.startswith("reversement:"):
                orig = by_name[c.split(":", 1)[1]]
                for key in ("type_diagnostic", "date_visite"):
                    assert orig["attendu"][key] == e["attendu"][key]
                assert orig["ref_bien"] == e["ref_bien"]
                assert orig["canonique"]["diagnostiqueur"] == e["canonique"]["diagnostiqueur"]
