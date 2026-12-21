"""Mock extraction of the roadworthiness tests, from the reader to the database (no network)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from diagbase import models as m
from diagbase.bootstrap import load_reference
from diagbase.config import Settings
from diagbase.db import session_factory
from diagbase.domaines.controle_technique.benchmark import BENCHMARK, values_match
from diagbase.domaines.controle_technique.demo.generator import generate
from diagbase.domaines.controle_technique.extraction import read_defect, read_mock, verdict_key
from diagbase.extraction.detection import detect_code, title_codes
from diagbase.extraction.lecture_mock import read
from diagbase.extraction.schemas import parse_extraction
from diagbase.extraction.service import read_document
from diagbase.pipeline.depot import deposit
from diagbase.pipeline.workers import run_until_idle

TEXTE = """Contrôle Auto du Brisemarre
CONTRÔLE TECHNIQUE PÉRIODIQUE
VÉHICULE
Immatriculation ZU-389-FJ
N° d'identification (VIN) ZQ3FPCV3DLA0MGK18
Marque Aurévia
Date de première immatriculation 10/11/2014
Kilométrage relevé 84 512 km
CENTRE
Centre de contrôle CTA BRISEMARRE
N° d'agrément du centre Z56C014
CONTRÔLE
Date du contrôle 02/03/2026
DÉFAILLANCES CONSTATÉES
Code | Libellé | Localisation
D02 | Feu stop inopérant | Arrière gauche Majeure
D09 | Essuie-glace inefficace | Mineure
D1? | Rotule de suspension usée | Avant droit Majeure
RÉSULTAT
Résultat du contrôle Défavorable (défaillances majeures)
Date limite de contre-visite 02/05/2026
"""


def test_detection_des_deux_types():
    assert detect_code(TEXTE) == "CT_PERIODIQUE"
    cv = TEXTE.replace("CONTRÔLE TECHNIQUE PÉRIODIQUE", "CONTRE-VISITE")
    cv += "Date du contrôle initial 15/01/2026\n"
    assert detect_code(cv) == "CT_CONTRE_VISITE"
    assert title_codes(cv) == {"CT_CONTRE_VISITE"}


def test_une_facture_de_garage_qui_cite_le_controle_technique_reste_une_facture():
    texte = (
        "Garage fictif\nFACTURE\nPréparation au contrôle technique périodique et "
        "contre-visite\nTotal TTC 120,00 €\n"
    )
    assert detect_code(texte) == "FACTURE"
    assert not title_codes(texte) & {"CT_PERIODIQUE", "CT_CONTRE_VISITE"}


def test_lecteur_mock_rien_d_invente():
    p = read(TEXTE, "CT_PERIODIQUE", False)
    assert p == read_mock(TEXTE, "CT_PERIODIQUE", False)
    assert p["vehicule"]["immatriculation"] == "ZU-389-FJ"
    assert p["vehicule"]["kilometrage"] == {"valeur": 84512.0, "unite": "km"}
    assert p["centre"]["raison_sociale"] == "CTA BRISEMARRE"
    assert p["date_controle"] == "2026-03-02"
    assert p["resultat"]["verdict"] == "DEFAVORABLE_MAJEURE"
    assert p["resultat"]["defaillances"] == [
        {
            "code": "D02",
            "libelle": "Feu stop inopérant",
            "gravite": "MAJEURE",
            "localisation": "Arrière gauche",
        },
        {
            "code": "D09",
            "libelle": "Essuie-glace inefficace",
            "gravite": "MINEURE",
            "localisation": None,
        },
        # A code that cannot be read stays empty, never guessed.
        {
            "code": None,
            "libelle": "Rotule de suspension usée",
            "gravite": "MAJEURE",
            "localisation": "Avant droit",
        },
    ]
    assert "code de défaillance illisible : « D1? »" in p["alertes"]
    # Not printed -> null (model, controller, initial date).
    assert p["vehicule"]["modele"] is None and p["centre"]["controleur"] is None
    assert p["controle_initial"] is None
    assert p["extrait_justificatif"].startswith("Résultat du contrôle")
    p["niveau_confiance"] = 0.9
    assert parse_extraction(p).resultat.verdict == "DEFAVORABLE_MAJEURE"  # type: ignore[attr-defined]


@pytest.mark.parametrize(
    ("line", "want"),
    [
        (
            "D07 - Déséquilibre de freinage important - Avant - MAJEURE",
            ("D07", "Déséquilibre de freinage important", "MAJEURE", "Avant"),
        ),
        (
            "D03 - Clignotant défectueux - MINEURE",
            ("D03", "Clignotant défectueux", "MINEURE", None),
        ),
        # Cells lost by OCR: the location is split off only when it is one we write.
        (
            "D05 Disque de frein usé Arrière droit Critique",
            ("D05", "Disque de frein usé", "CRITIQUE", "Arrière droit"),
        ),
        (
            "DO4 Pneumatique usé au-delà du témoin Majeure",
            ("D04", "Pneumatique usé au-delà du témoin", "MAJEURE", None),
        ),
    ],
)
def test_lignes_de_defaillance(line: str, want: tuple[str, str, str, str | None]):
    alertes: list[str] = []
    row = read_defect(line, alertes)
    assert row is not None
    assert (row["code"], row["libelle"], row["gravite"], row["localisation"]) == want
    assert alertes == []


def test_gravite_illisible_laissee_vide_avec_alerte():
    alertes: list[str] = []
    row = read_defect("D02 | Feu stop inopérant | Arrière gauche MAJEUKE", alertes)
    assert row is not None and row["gravite"] is None and row["code"] == "D02"
    assert alertes == ["verdict illisible : resultat.defaillances[D02].gravite (lu « MAJEUKE »)"]
    assert read_defect("Aucune défaillance particulière", []) is None


@pytest.mark.parametrize(
    ("ecrit", "attendu", "alerte"),
    [
        ("Favorable", "FAVORABLE", False),
        ("contrôle _Favorable", "FAVORABLE", False),
        ("oo Défavorable (défaillances majeures)", "DEFAVORABLE_MAJEURE", False),
        ("DÉFAVORABLE CRITIQUE", "DEFAVORABLE_CRITIQUE", False),
        # Never a verdict from a partial word: « Défavorable » alone does not say which.
        ("Défavorable", None, True),
        ("avorable", None, True),
    ],
)
def test_resultat_lu_tel_qu_ecrit(ecrit: str, attendu: str | None, alerte: bool):
    p = read_mock(
        TEXTE.replace("Défavorable (défaillances majeures)", ecrit), "CT_PERIODIQUE", True
    )
    assert p["resultat"]["verdict"] == attendu
    assert any(a.startswith("verdict illisible : resultat.verdict") for a in p["alertes"]) == alerte


def test_cle_du_resultat():
    assert verdict_key("du contrôle Favorable") == "favorable"
    assert verdict_key("Défavorable") == "defavorable"


def test_champs_attendus_introuvables():
    p = read_mock("CONTRÔLE TECHNIQUE PÉRIODIQUE\nrien", "CT_PERIODIQUE", False)
    assert {a for a in p["alertes"] if a.startswith("champ attendu")} == {
        "champ attendu introuvable : resultat.verdict",
        "champ attendu introuvable : vehicule.immatriculation",
        "champ attendu introuvable : vehicule.vin",
        "champ attendu introuvable : vehicule.kilometrage",
        "champ attendu introuvable : centre.numero_agrement",
        "champ attendu introuvable : date_controle",
    }
    assert p["resultat"]["defaillances"] == []


@pytest.fixture(scope="module")
def demo(tmp_path_factory: pytest.TempPathFactory) -> Path:
    out = tmp_path_factory.mktemp("demo-ct")
    generate(out, n=14, seed=42, docx_ratio=0.2)
    return out


def test_documents_de_demo_lus_comme_ecrits(demo: Path):
    settings = Settings(ai_provider="mock")
    verite = json.loads((demo / "verite_terrain.json").read_text(encoding="utf-8"))
    for e in verite:
        lu = read_document(demo / "pdf" / e["fichier"], settings)
        assert detect_code(lu.texte) == e["attendu"]["type_diagnostic"], e["fichier"]
        if e["scanne"]:
            continue
        got = read_mock(lu.texte, e["attendu"]["type_diagnostic"], False)
        for key in ("vehicule", "centre", "date_controle", "controle_initial", "resultat"):
            assert got[key] == e["attendu"][key], (e["fichier"], key)


def test_bout_en_bout_depot_pipeline_base(demo: Path, settings: Settings, session: Session):
    verite = {e["fichier"]: e for e in json.loads((demo / "verite_terrain.json").read_text())}
    load_reference(session, demo / "reference")
    for f in sorted((demo / "pdf").iterdir()):
        deposit(session, f.name, f.read_bytes(), "test", settings)
    session.commit()
    run_until_idle(session_factory(), settings)
    session.expire_all()
    rapports = session.scalars(select(m.Rapport)).all()
    statuts = {r.fichier_source: r.statut for r in rapports}
    assert all(r.type_detecte in ("CT_PERIODIQUE", "CT_CONTRE_VISITE") for r in rapports)
    # ERROR only for a mileage drop filed in the same batch as the earlier test: the check
    # could not see it yet, and the commit refuses it.
    errors = {n for n, s in statuts.items() if s == "ERROR"}
    assert all(any("kilometrage" in c for c in verite[n]["erreurs"]) for n in errors)
    assert set(statuts.values()) <= {"COMMITTED", "REVIEW_REQUIRED", "ERROR"}
    for name, e in verite.items():
        if set(e["erreurs"]) - {"centre_absent_reference"}:
            # A gap or a name variant never goes through on its own.
            assert statuts[name] in ("REVIEW_REQUIRED", "ERROR"), name
    committed = {n for n, s in statuts.items() if s == "COMMITTED"}
    assert committed, "aucun contrôle versé"
    rows = session.execute(text("SELECT fichier_source FROM v_controles_techniques")).scalars()
    assert set(rows) == committed
    scores = BENCHMARK.check_committed(session, verite)
    assert all(s.pct == 100 for s in scores.values()), {k: s.pct for k, s in scores.items()}


def test_comparaison_du_benchmark():
    assert values_match(84512.0, 84512.3) and not values_match(84512.0, 84514.0)
    assert values_match("CTA  Brisemarre", "cta brisemarre")
    assert values_match(None, None) and not values_match(None, "2026-05-02")


def test_controle_depose_avec_son_domaine_verse_de_bout_en_bout(
    demo: Path, settings: Settings, session: Session
):
    """Deposit with ``domaine="controle_technique"`` -> mock extraction -> quality -> commit
    into ``controles_techniques``."""
    verite = json.loads((demo / "verite_terrain.json").read_text(encoding="utf-8"))
    clean = next(
        e for e in verite if not e["erreurs"] and not e["scanne"] and e["fichier"].endswith(".pdf")
    )
    load_reference(session, demo / "reference")
    contenu = (demo / "pdf" / clean["fichier"]).read_bytes()
    deposit(session, clean["fichier"], contenu, "test", settings, domaine="controle_technique")
    session.commit()
    run_until_idle(session_factory(), settings)
    session.expire_all()
    rapport = session.scalars(select(m.Rapport)).one()
    assert rapport.domaine == "controle_technique"
    assert rapport.type_detecte == clean["attendu"]["type_diagnostic"]
    assert rapport.statut == "COMMITTED", rapport.message_erreur
    row = session.execute(text("SELECT * FROM v_controles_techniques")).mappings().one()
    assert row["vin"] == clean["canonique"]["vehicule"]["vin"]
    assert row["resultat"] == clean["canonique"]["resultat"]["verdict"]
    assert str(row["date_validite"] or "")[:10] == (clean["date_validite"] or "")
    assert row["rapport_id"] == rapport.id
