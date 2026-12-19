"""Zero wrong verdict: an OCR verdict that cannot be read cleanly is left empty (review),
never inverted nor invented.

``data/ocr_verdicts.json`` holds tesseract outputs of synthetic scans (generator of the
repository, seeds 1-4 and 42), among them every scan that produced a wrong verdict before the
fix. The mock reads them without tesseract; one end-to-end check runs OCR when available."""

from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import Any

import pytest

from diagbase.domaines.immobilier import extraction as h
from diagbase.domaines.immobilier.types import TypeDiagnostic
from diagbase.extraction.detection import detect_type
from diagbase.extraction.providers import MockProvider
from diagbase.extraction.verdicts import VerdictTally, audit_directory, audit_verdicts

DATA = Path(__file__).parent / "data" / "ocr_verdicts.json"


def _cases() -> list[dict[str, Any]]:
    cases: list[dict[str, Any]] = json.loads(DATA.read_text(encoding="utf-8"))
    return cases


def _mock(texte: str, code: str, ocr: bool = True) -> dict[str, Any]:
    out = MockProvider(ocr=ocr).extract(texte, TypeDiagnostic(code))
    payload: dict[str, Any] = json.loads(out.sortie_brute)
    return payload


def test_echantillon_ocr_zero_verdict_faux():
    tally = VerdictTally()
    for case in _cases():
        code = detect_type(case["texte"])
        assert code is not None and code.value == case["type"], case["source"]
        audit_verdicts(case["source"], case["attendu"], _mock(case["texte"], code.value), tally)
    assert tally.faux == []
    assert (tally.total, tally.exacts) == (61, 56)  # still reads them, does not just empty them


def test_verdicts_illisibles_vides_avec_alerte():
    by_source = {c["source"]: c for c in _cases()}
    case = by_source["seed2-n300/rapport_0019.pdf"]  # « Étiquette climat Œ »
    payload = _mock(case["texte"], case["type"])
    assert payload["resultat"]["classe_ges"] is None
    assert payload["resultat"]["classe_energie"] == "C"
    assert any(
        a.startswith(h.UNREADABLE_VERDICT + "resultat.classe_ges") for a in payload["alertes"]
    )


def test_texte_non_ocr_garde_la_valeur_hors_vocabulaire():
    # On a text layer the value is really written: « AUTRE: … » is kept (rule 4 of the prompt).
    payload = h.extract("Classe énergie : non communiquée", TypeDiagnostic.DPE)
    assert payload["resultat"]["classe_energie"] == "AUTRE: non communiquée"
    assert not any(a.startswith(h.UNREADABLE_VERDICT) for a in payload["alertes"])


@pytest.mark.parametrize(
    ("raw", "classe"),
    [
        ("D", "D"),
        ("C (91 à 150)", "C"),
        ("| ‘ : D", "D"),
        ("9 D", "D"),
        ("Lee . D", "D"),
        ("À", "AUTRE: À"),  # accented capital: not read as A, left to review
        ("_Æ", "AUTRE: _Æ"),
        ("x D E", "AUTRE: x D E"),  # two candidate letters: ambiguous
    ],
)
def test_classe_dpe_lue_seulement_si_sans_ambiguite(raw, classe):
    assert h._classe(raw) == classe


def test_point_controle_illisible_vide_avec_alerte():
    resultat = {"points_controle": [{"code": "E01", "resultat": "AUTRE: Cnfrme"}]}
    alertes = h.clear_unreadable_verdicts(resultat)
    assert resultat["points_controle"][0]["resultat"] is None
    assert alertes == [
        f"{h.UNREADABLE_VERDICT}resultat.points_controle[E01].resultat (lu « Cnfrme »)"
    ]


def test_code_a_un_seul_chiffre_illisible_mais_risque_garde():
    assert h.normalize_code("RO", "R") is None
    alertes: list[str] = []
    payload, _ = h._erp(h.Document("— RO - Inondation : bien exposé."), alertes)
    assert payload["risques"] == [{"code": None, "libelle": "Inondation", "exposition": "PRESENCE"}]
    # The risk cannot be attached to its code: it blocks until a human reads it (6 Dec).
    assert alertes == [
        "code de risque illisible : « RO »",
        f"{h.UNREADABLE_VERDICT}resultat.risques[illisible].exposition (lu « RO »)",
    ]


def test_grille_amiante_ocr_sans_bordures():
    texte = "\n".join(
        [
            "Mat. . : Loc... Rés.",
            "Colle de carrelage | Cuisine Prés.",
            "Conduit en fibres-ciment Chambre 2 | Abs.",
            "Plinthes en fibres-ciment Toiture Prés.",
            "Enduit de façade | | Combles | Abs.",
            "Calorifugeage | Cave | Absence .",
        ]
    )
    payload, _ = h._amiante(h.Document(texte))
    assert [(m["materiau"], m["localisation"], m["resultat"]) for m in payload["materiaux"]] == [
        ("Colle de carrelage", "Cuisine", "PRESENCE"),
        # location glued by OCR: not split (no guess), the verdict is still the material's
        ("Conduit en fibres-ciment Chambre 2", None, "ABSENCE"),
        ("Plinthes en fibres-ciment Toiture", None, "PRESENCE"),
        ("Enduit de façade", "Combles", "ABSENCE"),
        ("Calorifugeage", "Cave", "ABSENCE"),
    ]


def test_type_detecte_malgre_l_espace_ocr_apres_l_apostrophe():
    assert detect_type("ÉTAT DE L'INSTALLATION INTÉRIEURE D' ÉLECTRICITÉ") is (
        TypeDiagnostic.ELECTRICITE
    )
    assert detect_type("Installation  intérieure de\ngaz") is TypeDiagnostic.GAZ


def test_audit_apparie_un_materiau_colle_a_sa_localisation():
    tally = VerdictTally()
    attendu = {
        "resultat": {
            "materiaux": [{"materiau": "Conduit", "localisation": "Cave", "resultat": "ABSENCE"}]
        }
    }
    obtenu = {"resultat": {"materiaux": [{"materiau": "Conduit Cave", "resultat": "ABSENCE"}]}}
    audit_verdicts("r.pdf", attendu, obtenu, tally)
    assert (tally.total, tally.exacts, tally.faux) == (1, 1, [])


def test_audit_compte_inverses_et_inventes():
    tally = VerdictTally()
    attendu = {
        "resultat": {
            "presence_amiante": "ABSENCE",
            "materiaux": [{"materiau": "Dalle", "resultat": "ABSENCE"}],
        }
    }
    obtenu = {
        "resultat": {
            "presence_amiante": "PRESENCE",
            "materiaux": [
                {"materiau": "Dalle", "resultat": None},
                {"materiau": "Enduit", "resultat": "PRESENCE"},
            ],
        }
    }
    audit_verdicts("r.pdf", attendu, obtenu, tally)
    assert [(w.champ, w.nature) for w in tally.faux] == [
        ("resultat.presence_amiante", "inversé"),
        ("resultat.materiaux[Enduit].resultat", "inventé"),
    ]
    assert (tally.total, tally.exacts, tally.absents) == (2, 0, 1)


def _tesseract_fra() -> bool:
    if shutil.which("tesseract") is None:
        return False
    try:
        import pytesseract

        return "fra" in pytesseract.get_languages()
    except Exception:
        return False


@pytest.mark.skipif(not _tesseract_fra(), reason="tesseract (fra) absent")
def test_scans_generes_zero_verdict_faux(tmp_path):
    from diagbase.domaines.immobilier.demo.generator import generate

    generate(tmp_path, n=20, seed=42)  # 2 scans (électricité, DPE), deterministic
    verite = json.loads((tmp_path / "verite_terrain.json").read_text(encoding="utf-8"))
    res = audit_directory(tmp_path / "pdf", verite, scans_only=True)
    tally = res.par_source["scanné"]
    assert tally.total > 0 and tally.faux == []


# --- What the quality engine does with an emptied verdict (issue #15) -------------------------


@pytest.mark.parametrize("cas", ["classe_ges", "point"])
def test_verdict_illisible_part_en_revue(session, cas):
    from datetime import date

    from diagbase.extraction.schemas import parse_extraction
    from diagbase.quality.engine import evaluate
    from tests.factories import add_reference, dpe_payload, elec_payload

    add_reference(session)
    if cas == "classe_ges":
        payload = dpe_payload()
        payload["resultat"]["classe_ges"] = None
        champ = "resultat.classe_ges"
    else:
        payload = elec_payload()
        payload["resultat"]["points_controle"][0]["resultat"] = None
        champ = "resultat.points_controle[E01].resultat"
    payload["alertes"] = [f"{h.UNREADABLE_VERDICT}{champ} (lu « Œ »)"]
    ev = evaluate(session, parse_extraction(payload), today=date(2026, 11, 1))
    assert not ev.valide
