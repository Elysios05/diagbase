"""Mock extraction of the invoices, from the reader to the database (no network)."""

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
from diagbase.domaines.factures.benchmark import BENCHMARK, values_match
from diagbase.domaines.factures.demo.generator import generate
from diagbase.domaines.factures.extraction import parse_amount, read_mock
from diagbase.extraction.detection import code_scores, detect_code, title_codes
from diagbase.extraction.lecture_mock import read
from diagbase.extraction.schemas import parse_extraction
from diagbase.extraction.service import read_document
from diagbase.pipeline.depot import deposit
from diagbase.pipeline.workers import run_until_idle

TEXTE = """Papeterie Ventelune
FACTURE
FOURNISSEUR
Fournisseur Pap. Ventelune
Identifiant fournisseur 001918380
N° TVA intracommunautaire FR46001918380
Code postal 47310
Ville Valbrune
N° de facture PV-F2026-0001
Date de facture 02/03/2026
Code Désignation Quantité Prix unitaire HT TVA Montant HT
L01 Ramettes papier A4 80 g 10 4,50 € 20 % 45,00 €
LO2 Classeurs à levier dos 8 cm : 5 2,00 € 20 % 10,00 €
L03 Ligne abîmée ### illisible
Total HT 55,00 €
Total TVA 11,00 €
Total TTC 66,00 €
"""


def test_detection_facture_et_avoir():
    assert detect_code(TEXTE) == "FACTURE"
    avoir = TEXTE.replace("FACTURE\n", "AVOIR\n") + "Facture d'origine PV-F2025-0009\n"
    assert detect_code(avoir) == "AVOIR"
    assert title_codes(avoir) == {"AVOIR"}


def test_un_diagnostic_qui_cite_des_factures_reste_un_diagnostic():
    texte = "DIAGNOSTIC DE PERFORMANCE ENERGETIQUE\nd'après les factures d'énergie, total TTC 3 ans"
    assert detect_code(texte) == "DPE"
    assert "FACTURE" not in title_codes(texte)
    assert code_scores(texte)["DPE"] > code_scores(texte).get("FACTURE", 0)


def test_lecteur_mock_rien_d_invente():
    p = read(TEXTE, "FACTURE", False)
    assert p == read_mock(TEXTE, "FACTURE", False)
    assert p["fournisseur"]["raison_sociale"] == "Pap. Ventelune"
    assert p["numero"] == "PV-F2026-0001" and p["date_facture"] == "2026-03-02"
    assert p["total_ttc"] == {"valeur": 66.0, "unite": "€"}
    assert [ln["code"] for ln in p["lignes"]] == ["L01", "L02", "L03"]
    assert p["lignes"][1]["montant_ht"] == {"valeur": 10.0, "unite": "€"}
    # A line seen but not read keeps its code and nothing else, with an alert.
    assert p["lignes"][2] == {
        "code": "L03",
        "designation": None,
        "quantite": None,
        "prix_unitaire": None,
        "taux_tva": None,
        "montant_ht": None,
    }
    assert "ligne de facture illisible : lignes[L03]" in p["alertes"]
    # Not printed -> null, never deduced (due date, client, origin).
    assert p["date_echeance"] is None and p["client"]["raison_sociale"] is None
    assert p["facture_origine"] is None
    assert p["extrait_justificatif"] == "Total TTC 66,00 €"
    p["niveau_confiance"] = 0.9
    assert parse_extraction(p).numero == "PV-F2026-0001"  # type: ignore[attr-defined]


def test_code_de_ligne_illisible_garde_la_ligne_sans_code():
    p = read_mock(TEXTE.replace("L01 Ramettes", "Lot Ramettes"), "FACTURE", True)
    assert p["lignes"][0]["code"] is None
    assert p["lignes"][0]["montant_ht"] == {"valeur": 45.0, "unite": "€"}
    assert any("code de ligne illisible" in a for a in p["alertes"])


def test_champs_attendus_introuvables():
    p = read_mock("FACTURE\nrien d'autre", "FACTURE", False)
    assert {a for a in p["alertes"] if a.startswith("champ attendu")} == {
        "champ attendu introuvable : numero",
        "champ attendu introuvable : date_facture",
        "champ attendu introuvable : fournisseur.identifiant",
        "champ attendu introuvable : total_ttc",
    }


@pytest.mark.parametrize(
    ("raw", "want"),
    [
        ("Total TTC 1 234,50 €", {"valeur": 1234.5, "unite": "€"}),
        ("Net à déduire : --29,40 EUR", {"valeur": -29.4, "unite": "EUR"}),
        ("Montant 12", {"valeur": 12.0, "unite": None}),
        ("aucun", None),
    ],
)
def test_montants(raw: str, want: object):
    assert parse_amount(raw) == want


@pytest.fixture(scope="module")
def demo(tmp_path_factory: pytest.TempPathFactory) -> Path:
    out = tmp_path_factory.mktemp("demo-factures")
    generate(out, n=12, seed=42, docx_ratio=0.2)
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
        for key in ("fournisseur", "client", "numero", "date_facture", "total_ttc", "lignes"):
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
    assert all(r.type_detecte in ("FACTURE", "AVOIR") for r in rapports)
    # ERROR only for a duplicate filed in the same batch as its original: the check could not
    # see it yet, and the commit refuses it (never overwrites an invoice).
    errors = {n for n, s in statuts.items() if s == "ERROR"}
    assert all(any("doublon" in c for c in verite[n]["erreurs"]) for n in errors)
    assert set(statuts.values()) <= {"COMMITTED", "REVIEW_REQUIRED", "ERROR"}
    for name, e in verite.items():
        planted = {c.split(":")[0] for c in e["erreurs"]} - {"alias_raison_sociale"}
        planted.discard("fournisseur_absent_reference")
        if planted or "alias_raison_sociale" in e["erreurs"]:
            # An inconsistency or a name variant never goes through on its own.
            assert statuts[name] in ("REVIEW_REQUIRED", "ERROR"), name
    committed = {n for n, s in statuts.items() if s == "COMMITTED"}
    assert committed, "aucune facture versée"
    rows = session.execute(text("SELECT fichier_source FROM v_factures")).scalars().all()
    assert set(rows) == committed
    scores = BENCHMARK.check_committed(session, verite)
    assert all(s.pct == 100 for s in scores.values()), {k: s.pct for k, s in scores.items()}


def test_comparaison_du_benchmark():
    assert values_match(66.0, 66.001) and not values_match(66.0, 66.1)
    assert values_match("Pap.  Ventelune", "pap ventelune")
    assert not values_match(None, 1)


def test_facture_deposee_avec_son_domaine_versee_de_bout_en_bout(
    demo: Path, settings: Settings, session: Session
):
    """Deposit with ``domaine="factures"`` -> mock extraction (no real estate enumeration on
    the way to the provider) -> quality -> commit into ``factures``."""
    verite = json.loads((demo / "verite_terrain.json").read_text(encoding="utf-8"))
    clean = next(
        e for e in verite if not e["erreurs"] and not e["scanne"] and e["fichier"].endswith(".pdf")
    )
    load_reference(session, demo / "reference")
    contenu = (demo / "pdf" / clean["fichier"]).read_bytes()
    deposit(session, clean["fichier"], contenu, "test", settings, domaine="factures")
    session.commit()
    run_until_idle(session_factory(), settings)
    session.expire_all()
    rapport = session.scalars(select(m.Rapport)).one()
    assert rapport.domaine == "factures"
    assert rapport.type_detecte == clean["attendu"]["type_diagnostic"]
    assert rapport.statut == "COMMITTED", rapport.message_erreur
    row = session.execute(text("SELECT * FROM v_factures")).mappings().one()
    assert row["numero"] == clean["canonique"]["numero"]
    assert row["total_ttc"] == clean["canonique"]["total_ttc"]["valeur"]
    assert row["rapport_id"] == rapport.id
