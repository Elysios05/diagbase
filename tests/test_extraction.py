from __future__ import annotations

import json
import shutil
from pathlib import Path
from types import SimpleNamespace

import pytest

from diagbase.config import Settings
from diagbase.domaines.immobilier import extraction as heuristique
from diagbase.domaines.immobilier.types import TypeDiagnostic as T
from diagbase.extraction import lecture_mock, providers
from diagbase.extraction.detection import detect_type
from diagbase.extraction.pdftext import Word, extract_text, render_lines
from diagbase.extraction.prompts import build_messages, system_prompt
from diagbase.extraction.schemas import parse_extraction
from diagbase.extraction.service import estimate_cost, run_extraction

SYSTEM_PROMPT = system_prompt(heuristique.EXTRACTION)


@pytest.fixture(scope="module")
def demo(tmp_path_factory) -> tuple[Path, list[dict]]:
    from diagbase.domaines.immobilier.demo.generator import generate

    out = tmp_path_factory.mktemp("demo")
    generate(out, n=30, seed=7)
    return out, json.loads((out / "verite_terrain.json").read_text(encoding="utf-8"))


def _norm(v):
    if isinstance(v, str):
        return " ".join(v.lower().split())
    return v


@pytest.mark.parametrize("scanned", [False])
def test_mock_retrouve_les_valeurs_ecrites(demo, scanned):
    out, vt = demo
    s = Settings(ai_provider="mock")
    checked = 0
    for e in vt:
        if e["scanne"] != scanned:
            continue
        o = run_extraction(out / "pdf" / e["fichier"], s)
        p = json.loads(o.sortie_brute)
        parse_extraction(p)
        a = e["attendu"]
        assert o.type_detecte == a["type_diagnostic"]
        for k in ("adresse", "code_postal", "ville", "type_bien", "lot", "annee_construction"):
            assert _norm(p["bien"][k]) == _norm(a["bien"][k]), (e["fichier"], k)
        assert p["date_visite"] == a["date_visite"], e["fichier"]
        assert _norm(p["diagnostiqueur"]["raison_sociale"]) == _norm(
            a["diagnostiqueur"]["raison_sociale"]
        )
        if a["type_diagnostic"] in ("ELECTRICITE", "GAZ"):
            got = {(x["code"], x["resultat"]) for x in p["resultat"]["points_controle"]}
            want = {(x["code"], x["resultat"]) for x in a["resultat"]["points_controle"]}
            assert got == want, e["fichier"]
        elif a["type_diagnostic"] == "DPE":
            for k in ("classe_energie", "classe_ges"):
                assert p["resultat"][k] == a["resultat"][k]
        # Exact citation, word for word (line breaks of the layout aside).
        assert p["extrait_justificatif"]
        assert " ".join(p["extrait_justificatif"].split()) in " ".join(o.texte.split())
        assert o.tokens_entree > 0 and o.cout_estime > 0
        checked += 1
    assert checked >= 20


@pytest.mark.skipif(shutil.which("tesseract") is None, reason="tesseract absent")
def test_ocr_de_repli_sur_pdf_scanne(demo):
    out, vt = demo
    e = next(x for x in vt if x["scanne"])
    o = run_extraction(out / "pdf" / e["fichier"], Settings(ai_provider="mock"))
    assert o.ocr_utilise
    p = json.loads(o.sortie_brute)
    assert p["niveau_confiance"] <= 0.8 and "texte obtenu par OCR" in p["alertes"]
    assert p["bien"]["code_postal"] == e["attendu"]["bien"]["code_postal"]


def test_ocr_desactive_ou_absent(demo, monkeypatch):
    out, vt = demo
    e = next(x for x in vt if x["scanne"])
    r = extract_text(out / "pdf" / e["fichier"], ocr_enabled=False)
    assert not r.ocr_utilise and any("OCR désactivé" in a for a in r.alertes)
    monkeypatch.setattr("diagbase.extraction.pdftext.ocr_available", lambda: False)
    r2 = extract_text(out / "pdf" / e["fichier"])
    assert any("tesseract absent" in a for a in r2.alertes)
    o = run_extraction(out / "pdf" / e["fichier"], Settings(ai_provider="mock", ocr_enabled=False))
    assert o.type_detecte is None and json.loads(o.sortie_brute)["type_diagnostic"] is None


def test_pdf_illisible(tmp_path):
    bad = tmp_path / "x.pdf"
    bad.write_bytes(b"%PDF-1.4 garbage")
    r = extract_text(bad)
    assert r.texte == "" and r.alertes


def test_detection_du_type():
    assert (
        detect_type("DIAGNOSTIC DE PERFORMANCE ÉNERGÉTIQUE\nÉmissions de gaz à effet de serre")
        == T.DPE
    )
    assert detect_type("État de l'installation intérieure de gaz") == T.GAZ
    assert detect_type("État de l'installation intérieure d'électricité") == T.ELECTRICITE
    assert detect_type("Constat de risque d'exposition au plomb (CREP)") == T.PLOMB
    assert detect_type("Rapport de repérage des matériaux contenant de l'amiante") == T.AMIANTE
    assert detect_type("État relatif à la présence de termites") == T.TERMITES
    assert detect_type("Facture d'électricien") is None
    assert detect_type("") is None


def test_routage_prompt_et_schema():
    msgs = build_messages("texte", T.PLOMB)
    assert msgs[0]["content"] == SYSTEM_PROMPT and "null" in SYSTEM_PROMPT
    assert "concentration_max" in msgs[1]["content"] and "CREP" in msgs[1]["content"]
    assert "points_controle" in build_messages("t", T.GAZ)[1]["content"]
    assert "rejetée" in build_messages("t", T.DPE, tentative=1)[1]["content"]


def test_rendu_des_grilles():
    words = [
        Word("Code", 10, 100),
        Word("Libellé", 40, 100),
        Word("Rés.", 200, 100),
        Word("Loc.", 240, 100),
        Word("Obs.", 300, 100),
        Word("E01", 10, 112),
        Word("Prise", 40, 112),
        Word("de", 70, 112),
        Word("terre", 85, 112),
        Word("A", 200, 112),
        Word("Absente", 300, 112),
    ]
    lines = render_lines(words).splitlines()
    assert lines[0] == "Code | Libellé | Rés. | Loc. | Obs."
    assert lines[1] == "E01 | Prise de terre | A |  | Absente"


def test_heuristique_regles_absolues():
    texte = "État de l'installation intérieure d'électricité\nAdresse du bien 1 rue A\n"
    p = heuristique.extract(texte, T.ELECTRICITE)
    assert p["bien"]["code_postal"] is None and p["date_visite"] is None
    assert p["resultat"]["points_controle"] == []
    assert "champ attendu introuvable : date_visite" in p["alertes"]
    assert heuristique.parse_mesure("1 230,5 kWhEP/m².an") == {
        "valeur": 1230.5,
        "unite": "kWhEP/m².an",
    }
    assert heuristique.parse_mesure("42") == {"valeur": 42.0, "unite": None}
    assert heuristique.parse_mesure(None) is None
    assert heuristique.parse_date("3 février 2020") == "2020-02-03"
    assert heuristique.parse_date("hier") is None
    assert heuristique.parse_type_bien("Château") == "AUTRE: Château"
    assert lecture_mock.clean_ocr("Surf.: 12 m? | 3 ug/cm?") == "Surf.: 12 m² | 3 µg/cm²"


def test_litellm_mocke(monkeypatch):
    import litellm

    calls = {}

    def fake_completion(**kwargs):
        calls.update(kwargs)
        msg = SimpleNamespace(content='{"type_diagnostic": "DPE"}')
        return SimpleNamespace(
            choices=[SimpleNamespace(message=msg, finish_reason="length")],
            usage=SimpleNamespace(prompt_tokens=1200, completion_tokens=300),
        )

    monkeypatch.setattr(litellm, "completion", fake_completion)
    monkeypatch.setattr(litellm, "supports_response_schema", lambda model: True)
    s = Settings(ai_provider="litellm", ai_model="fournisseur/modele-test")
    p = providers.get_provider(s)
    out = p.extract("texte", T.DPE, tentative=1)
    assert calls["model"] == "fournisseur/modele-test" and calls["temperature"] == 0.2
    assert calls["response_format"] == {"type": "json_object"}
    assert (out.tokens_entree, out.tokens_sortie) == (1200, 300)
    assert "tronquée" in out.sortie_brute
    assert estimate_cost(s, 1_000_000, 1_000_000) == 18.0


def test_fournisseur_inconnu():
    with pytest.raises(ValueError):
        providers.get_provider(Settings(ai_provider="oracle"))


def test_cache_du_texte(demo, monkeypatch, tmp_path):
    out, vt = demo
    src = out / "pdf" / vt[0]["fichier"]
    pdf = tmp_path / "r.pdf"
    pdf.write_bytes(src.read_bytes())
    s = Settings(ai_provider="mock")
    first = run_extraction(pdf, s)
    assert (tmp_path / "r.pdf.texte.ocr-fra.json").exists()
    monkeypatch.setattr(
        "diagbase.extraction.service.extract_text",
        lambda *a, **k: (_ for _ in ()).throw(AssertionError("pas de cache")),
    )
    assert run_extraction(pdf, s).texte == first.texte


def test_detection_nouveaux_types():
    assert detect_type("ÉTAT DES RISQUES ET POLLUTIONS\nZone de sismicité 3") == T.ERP
    assert detect_type("Mesurage de la superficie privative (loi Carrez)") == T.CARREZ
    # « risques de contact direct » (électricité) must not look like an ERP.
    assert (
        detect_type(
            "État de l'installation intérieure d'électricité\nMatériels présentant des risques"
        )
        == T.ELECTRICITE
    )


def test_mock_nouveaux_types_toutes_mises_en_page(tmp_path):
    from diagbase.domaines.immobilier.demo.generator import generate

    generate(tmp_path, n=60, seed=11)
    vt = json.loads((tmp_path / "verite_terrain.json").read_text(encoding="utf-8"))
    s = Settings(ai_provider="mock")
    seen = set()
    for e in vt:
        a = e["attendu"]
        if e["scanne"] or a["type_diagnostic"] not in ("TERMITES", "ERP", "CARREZ"):
            continue
        seen.add((e["cabinet"], a["type_diagnostic"]))
        p = json.loads(run_extraction(tmp_path / "pdf" / e["fichier"], s).sortie_brute)
        parse_extraction(p)
        if a["type_diagnostic"] == "ERP":
            got = {(x["code"], x["exposition"]) for x in p["resultat"]["risques"]}
            assert got == {(x["code"], x["exposition"]) for x in a["resultat"]["risques"]}
            assert p["resultat"]["zone_sismicite"] == a["resultat"]["zone_sismicite"]
        else:
            assert p["resultat"] == a["resultat"], e["fichier"]
    assert len(seen) >= 8


def test_tolerance_au_bruit_ocr():
    from diagbase.extraction.pdftext import render_ocr_data

    assert heuristique.normalize_code("Go01", "EG") == "G01"
    assert heuristique.normalize_code("RO1", "R") == "R01"
    assert heuristique.normalize_code("-G04.", "EG") == "G04"
    assert heuristique.normalize_code("Inondation", "R") is None
    assert heuristique.split_row("RO1 Inondation Non", "R") == ("R01", ["Inondation Non"])
    row = heuristique.split_row("Go01 | | .Tuyauteries fixes d'alimentation | C", "G")
    assert heuristique._grid_point(row) == {
        "code": "G01",
        "libelle": "Tuyauteries fixes d'alimentation",
        "resultat": "CONFORME",
        "localisation": None,
        "commentaire": None,
    }
    row = heuristique.split_row("G03 -| | Raccordement | NV |  | Partie non accessible", "G")
    p = heuristique._grid_point(row)
    assert (p["localisation"], p["commentaire"]) == (None, "Partie non accessible")
    row = heuristique.split_row("E02 | Prise | A | Cuisine | Fil nu", "E")
    p = heuristique._grid_point(row)
    assert (p["localisation"], p["commentaire"]) == ("Cuisine", "Fil nu")
    assert heuristique._grid_point(("E01", ["sans résultat"])) is None
    assert heuristique._erp_row(("R04", ["Feux de forêt :", "Oui"]))["exposition"] == "PRESENCE"
    assert heuristique._erp_row(("R04", ["Feux de forêt"])) is None

    # Tesseract boxes: header split on two lines is merged, rows keep their columns.
    words = [
        ("Code", 1, 10, 100),
        ("Risque", 1, 60, 100),
        ("Expo.", 2, 300, 104),
        ("R01", 3, 10, 120),
        ("Inondation", 3, 60, 121),
        ("Oui", 3, 300, 122),
    ]
    data = {
        "text": [w[0] for w in words],
        "conf": [90] * 6,
        "block_num": [1] * 6,
        "par_num": [1] * 6,
        "line_num": [w[1] for w in words],
        "left": [w[2] for w in words],
        "top": [w[3] for w in words],
    }
    assert render_ocr_data(data, 1.0).splitlines() == [
        "Code | Risque | Expo.",
        "R01 | Inondation | Oui",
    ]
