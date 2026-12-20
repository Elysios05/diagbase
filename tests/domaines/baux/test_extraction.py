"""Mock extraction of the leases, from the reader to the database (no network)."""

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
from diagbase.domaines.baux.benchmark import BENCHMARK, values_match
from diagbase.domaines.baux.demo.generator import generate
from diagbase.domaines.baux.extraction import (
    parse_amount,
    parse_duration,
    parse_modalite,
    read_mock,
)
from diagbase.extraction.detection import code_scores, detect_code, title_codes
from diagbase.extraction.lecture_mock import read
from diagbase.extraction.schemas import parse_extraction
from diagbase.extraction.service import read_document
from diagbase.pipeline.depot import deposit
from diagbase.pipeline.workers import run_until_idle

TEXTE = """SCI des Tilleuls
CONTRAT DE LOCATION — LOGEMENT VIDE
BAILLEUR
Nom du bailleur S.C.I. LES TILLEULS
Identifiant du bailleur 027013132
Adresse du bailleur 14 bd des Aubépines, 47310 Valbrune
LOCATAIRES
Locataires Mme Ondine Calvérac ; M. Basile Morvaneau
LOGEMENT
Adresse du logement 12 rue des Glycinettes
Code postal du logement 71240
Commune du logement Saint-Corvelin
Type de logement Appartement
Surface du logement 50 m²
Nombre de pièces principales 2
CONDITIONS
Date de signature 10/02/2026
Date de prise d'effet 01/03/2026
Durée du bail 3 ans
Loyer hors charges 7 800,00 €/an
Montant des charges 40,00 €/mois
Modalité des charges Provision sur charges
Dépôt de garantie 650,00 €
Annexes : diagnostic de performance énergétique (DPE) ; état des risques et pollutions (ERP) ;
constat de risque d'exposition au plomb (CREP).
"""


def test_detection_bail_vide_et_meuble():
    assert detect_code(TEXTE) == "BAIL_VIDE"
    meuble = TEXTE.replace("LOGEMENT VIDE", "LOGEMENT MEUBLÉ")
    assert detect_code(meuble) == "BAIL_MEUBLE"
    assert title_codes(meuble) >= {"BAIL_MEUBLE"} and "BAIL_VIDE" not in title_codes(meuble)
    formulaire = TEXTE.replace(
        "CONTRAT DE LOCATION — LOGEMENT VIDE", "BAIL D'HABITATION - LOCATION MEUBLÉE"
    )
    assert detect_code(formulaire) == "BAIL_MEUBLE"


def test_le_titre_du_bail_l_emporte_sur_les_diagnostics_annexes():
    """Even quoted three times, the appendices never outweigh the lease title."""
    annexes = (
        "Diagnostic de performance énergétique (DPE) ; état des risques et pollutions (ERP) ; "
        "constat de risque d'exposition au plomb ; repérage amiante\n"
    )
    texte = TEXTE + annexes * 3
    scores = code_scores(texte)
    assert detect_code(texte) == "BAIL_VIDE"
    assert scores["BAIL_VIDE"] > max(scores[c] for c in ("DPE", "ERP", "PLOMB", "AMIANTE"))


def test_un_diagnostic_qui_cite_un_bail_reste_un_diagnostic():
    texte = (
        "DIAGNOSTIC DE PERFORMANCE ENERGETIQUE\nLogement loué (bail en cours), contrat de "
        "location d'un logement meublé signé en 2024.\nClasse énergie : D\n"
    )
    assert detect_code(texte) == "DPE"
    assert not {"BAIL_VIDE", "BAIL_MEUBLE"} & title_codes(texte)


def test_lecteur_mock_rien_d_invente():
    p = read(TEXTE, "BAIL_VIDE", False)
    assert p == read_mock(TEXTE, "BAIL_VIDE", False)
    assert p["bailleur"] == {
        "nom": "S.C.I. LES TILLEULS",
        "identifiant": "027013132",
        "adresse": "14 bd des Aubépines, 47310 Valbrune",
    }
    assert p["locataires"] == [{"nom": "Mme Ondine Calvérac"}, {"nom": "M. Basile Morvaneau"}]
    assert p["logement"]["surface"] == {"valeur": 50.0, "unite": "m²"}
    assert p["date_effet"] == "2026-03-01" and p["date_signature"] == "2026-02-10"
    # Written as printed: a yearly rent stays yearly, a term in years stays in years.
    assert p["loyer_hc"] == {"valeur": 7800.0, "unite": "€/an"}
    assert p["duree"] == {"valeur": 3.0, "unite": "ans"}
    assert p["modalite_charges"] == "PROVISION"
    assert p["depot_garantie"] == {"valeur": 650.0, "unite": "€"}
    # Not printed -> null, never deduced (lot, rent index).
    assert p["logement"]["lot"] is None and p["indice_reference"] is None
    assert p["alertes"] == []
    assert p["extrait_justificatif"] == "Loyer hors charges 7 800,00 €/an"
    p["niveau_confiance"] = 0.9
    assert parse_extraction(p).loyer_hc.valeur == 7800.0  # type: ignore[attr-defined]


def test_champs_attendus_introuvables_et_modalite_illisible():
    p = read_mock("CONTRAT DE LOCATION\nModalité des charges au réel", "BAIL_VIDE", True)
    assert p["modalite_charges"] is None
    assert "modalité des charges illisible : « au réel »" in p["alertes"]
    assert {a for a in p["alertes"] if a.startswith("champ attendu")} == {
        f"champ attendu introuvable : {c}"
        for c in (
            "bailleur.nom",
            "bailleur.identifiant",
            "locataires",
            "logement.adresse",
            "date_effet",
            "duree",
            "loyer_hc",
        )
    }


@pytest.mark.parametrize(
    ("raw", "want"),
    [
        ("Loyer hors charges 7 800,00 €/an", {"valeur": 7800.0, "unite": "€/an"}),
        ("Loyer HC .... 650,00 € / mois", {"valeur": 650.0, "unite": "€/mois"}),
        ("Dépôt de garantie 1 300,00 €", {"valeur": 1300.0, "unite": "€"}),
        ("Montant 12", {"valeur": 12.0, "unite": None}),
        ("aucun", None),
        (None, None),
    ],
)
def test_montants(raw: str | None, want: object):
    assert parse_amount(raw) == want


def test_durees_et_modalites():
    assert parse_duration("Durée du bail 36 mois") == {"valeur": 36.0, "unite": "mois"}
    assert parse_duration("1 an") == {"valeur": 1.0, "unite": "an"}
    assert parse_duration("trois ans") is None and parse_duration(None) is None
    assert parse_modalite("Forfait de charges") == "FORFAIT"
    assert parse_modalite("provision ou forfait") is None  # ambiguous: not chosen
    assert parse_modalite(None) is None


@pytest.fixture(scope="module")
def demo(tmp_path_factory: pytest.TempPathFactory) -> Path:
    out = tmp_path_factory.mktemp("demo-baux")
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
        for key, value in e["attendu"].items():
            assert got[key] == value, (e["fichier"], key)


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
    assert all(r.type_detecte in ("BAIL_VIDE", "BAIL_MEUBLE") for r in rapports)
    assert all(r.domaine == "baux" for r in rapports)
    assert set(statuts.values()) <= {"COMMITTED", "REVIEW_REQUIRED"}
    for name, e in verite.items():
        planted = set(e["erreurs"]) - {"bailleur_absent_reference"}
        if planted:
            # A gap or a name variant never goes through on its own.
            assert statuts[name] == "REVIEW_REQUIRED", name
    committed = {n for n, s in statuts.items() if s == "COMMITTED"}
    assert committed, "aucun bail versé"
    rows = session.execute(text("SELECT fichier_source FROM v_baux")).scalars().all()
    assert set(rows) == committed
    scores = BENCHMARK.check_committed(session, verite)
    assert all(s.pct == 100 for s in scores.values()), {k: s.pct for k, s in scores.items()}


def test_comparaison_du_benchmark():
    assert values_match(650.0, 650.001) and not values_match(650.0, 651)
    assert values_match("S.C.I.  des Tilleuls", "s c i des tilleuls")
    assert not values_match(None, 1)


def test_bail_depose_avec_son_domaine_verse_de_bout_en_bout(
    demo: Path, settings: Settings, session: Session
):
    """Deposit with ``domaine="baux"`` -> mock extraction -> quality -> commit into ``baux``,
    with the monthly rent and the end of the lease computed when filing."""
    verite = json.loads((demo / "verite_terrain.json").read_text(encoding="utf-8"))
    clean = next(
        e for e in verite if not e["erreurs"] and not e["scanne"] and e["fichier"].endswith(".pdf")
    )
    load_reference(session, demo / "reference")
    contenu = (demo / "pdf" / clean["fichier"]).read_bytes()
    deposit(session, clean["fichier"], contenu, "test", settings, domaine="baux")
    session.commit()
    run_until_idle(session_factory(), settings)
    session.expire_all()
    rapport = session.scalars(select(m.Rapport)).one()
    assert rapport.domaine == "baux"
    assert rapport.type_detecte == clean["attendu"]["type_diagnostic"]
    assert rapport.statut == "COMMITTED", (rapport.message_erreur, rapport.evaluation)
    row = session.execute(text("SELECT * FROM v_baux")).mappings().one()
    assert row["loyer_hc"] == pytest.approx(clean["canonique"]["loyer_hc"]["valeur"])
    assert str(row["date_fin"])[:10] == clean["date_fin"]
    assert row["bailleur"] == clean["canonique"]["bailleur"]["nom"]
    assert row["rapport_id"] == rapport.id
