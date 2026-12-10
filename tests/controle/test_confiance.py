"""Per-field confidence (issue #104): one test per rule."""

from __future__ import annotations

import copy
import json
from datetime import date
from typing import Any

import pytest

from diagbase import models as m
from diagbase.extraction.schemas import parse_extraction
from diagbase.quality.aliases import upsert_alias
from diagbase.quality.confiance import (
    RAISON_ALIAS,
    RAISON_HORS_LISTE,
    RAISON_INTROUVABLE,
    RAISON_NEUTRALISEE,
    RAISON_NON_SCORE,
    RAISON_OCR,
    RAISON_POSITION_INCONNUE,
    RAISON_REFERENCE_OK,
    Confiance,
    champs_valeurs,
    confiance_par_champ,
)
from diagbase.quality.engine import evaluate
from tests.factories import add_reference, dpe_payload, elec_payload

TODAY = date(2026, 11, 1)


@pytest.fixture
def ref(session):
    add_reference(session)


def _zone(page: int = 1) -> dict[str, float]:
    return {
        "page": page,
        "x0": 10.0,
        "top": 20.0,
        "x1": 80.0,
        "bottom": 32.0,
        "largeur_page": 595.0,
        "hauteur_page": 842.0,
    }


def _partout(payload: dict[str, Any]) -> dict[str, list[dict[str, float]]]:
    """Fake ``Rapport.positions`` (shape of issue #102): every non-null value found on page 1."""
    return {path: [_zone()] for path in champs_valeurs(payload)}


def _rapport(
    session: Any,
    payload: dict[str, Any],
    *,
    positions: Any = "partout",
    brut: dict[str, Any] | None = None,
    ocr: bool = False,
    neutralisations: list[str] | None = None,
    scored: bool = True,
) -> m.Rapport:
    rapport = m.Rapport(
        json_extrait=payload,
        sortie_brute=json.dumps(brut if brut is not None else payload),
        ocr_utilise=ocr,
        neutralisations=neutralisations or [],
    )
    if scored:
        rapport.evaluation = evaluate(
            session, parse_extraction(payload), neutralisations, today=TODAY
        ).to_dict()
    # Until #102 lands, ``positions`` is a plain attribute on the instance.
    rapport.positions = _partout(payload) if positions == "partout" else positions  # type: ignore[attr-defined]
    return rapport


def test_champ_trouve_et_conforme_est_sur(session, ref):
    conf = confiance_par_champ(session, _rapport(session, dpe_payload()))
    ville = conf["bien.ville"]
    assert ville.niveau == "sure"
    assert ville.raisons == [
        "retrouvée telle quelle dans le document (page 1)",
        RAISON_REFERENCE_OK,
    ]
    # A field the reference does not cover: found in the document is enough.
    assert conf["resultat.classe_energie"].niveau == "sure"
    assert {c.niveau for c in conf.values()} == {"sure"}


def test_pages_citees(session, ref):
    payload = dpe_payload()
    positions = _partout(payload)
    positions["bien.adresse"] = [_zone(3), _zone(1), _zone(3)]
    conf = confiance_par_champ(session, _rapport(session, payload, positions=positions))
    assert conf["bien.adresse"].raisons[0] == "retrouvée telle quelle dans le document (page 1, 3)"
    positions["bien.adresse"] = [{"x0": 1.0}]
    conf = confiance_par_champ(session, _rapport(session, payload, positions=positions))
    assert conf["bien.adresse"].raisons[0] == "retrouvée telle quelle dans le document"


def test_champ_null_sans_niveau(session, ref):
    payload = dpe_payload()
    payload["bien"]["reference_cadastrale"] = None
    payload["resultat"]["emissions_ges"] = {"valeur": None, "unite": None}
    payload["synthese"] = ""
    conf = confiance_par_champ(session, _rapport(session, payload))
    assert "bien.reference_cadastrale" not in conf
    assert "resultat.emissions_ges" not in conf
    assert "synthese" not in conf
    for meta in ("type_diagnostic", "niveau_confiance", "alertes"):
        assert meta not in conf


def test_sans_extraction_rien(session):
    assert confiance_par_champ(session, m.Rapport(json_extrait=None)) == {}


def test_introuvable_dans_le_document_est_douteuse(session, ref):
    payload = dpe_payload()
    positions = _partout(payload)
    del positions["resultat.classe_energie"]
    positions["bien.ville"] = []
    conf = confiance_par_champ(session, _rapport(session, payload, positions=positions))
    assert conf["resultat.classe_energie"] == Confiance("douteuse", [RAISON_INTROUVABLE])
    assert conf["bien.ville"].niveau == "douteuse"
    assert RAISON_REFERENCE_OK in conf["bien.ville"].raisons


def test_positions_inconnues_a_verifier(session, ref):
    conf = confiance_par_champ(session, _rapport(session, dpe_payload(), positions=None))
    assert conf["bien.ville"].niveau == "a_verifier"
    assert RAISON_POSITION_INCONNUE in conf["bien.ville"].raisons


def test_ocr_a_verifier(session, ref):
    conf = confiance_par_champ(session, _rapport(session, dpe_payload(), ocr=True))
    assert conf["resultat.classe_energie"].niveau == "a_verifier"
    assert RAISON_OCR in conf["resultat.classe_energie"].raisons


def test_desaccord_reference_a_verifier(session, ref):
    payload = dpe_payload()
    payload["bien"]["ville"] = "Valbrune-les-Bains"
    conf = confiance_par_champ(session, _rapport(session, payload))
    ville = conf["bien.ville"]
    assert ville.niveau == "a_verifier"
    assert ville.raisons[-1] == (
        "en désaccord avec la base de référence : ville du bien conforme à la référence "
        "(document : Valbrune-les-Bains ≠ référence : Valbrune)"
    )
    assert conf["bien.adresse"].niveau == "sure"


def test_inconnu_du_registre_a_verifier(session, ref):
    payload = dpe_payload(diagnostiqueur__numero_certification="CERT-INCONNU-9")
    conf = confiance_par_champ(session, _rapport(session, payload))
    numero = conf["diagnostiqueur.numero_certification"]
    assert numero.niveau == "a_verifier"
    assert "inconnue du registre" in numero.raisons[-1]


def test_desaccord_neutralise_par_relecteur(session, ref):
    payload = dpe_payload()
    payload["bien"]["ville"] = "Valbrune-les-Bains"
    rapport = _rapport(session, payload, neutralisations=["bien.ville"])
    ville = confiance_par_champ(session, rapport)["bien.ville"]
    assert ville.niveau == "sure"
    assert RAISON_NEUTRALISEE in ville.raisons


def test_corrige_par_alias_a_verifier(session, ref):
    upsert_alias(
        session, "diagnostiqueur.raison_sociale", "Diag. Hirondelle", "Diagnostics Hirondelle", "t"
    )
    brut = dpe_payload(diagnostiqueur__raison_sociale="Diag. Hirondelle")
    rapport = _rapport(session, dpe_payload(), brut=brut)
    conf = confiance_par_champ(session, rapport)
    raison = conf["diagnostiqueur.raison_sociale"]
    assert raison.niveau == "a_verifier"
    assert f"{RAISON_ALIAS} : le document indique « Diag. Hirondelle »" in raison.raisons
    assert RAISON_REFERENCE_OK in raison.raisons
    # The raw answer had no value for the field: nothing to say about an alias.
    brut["diagnostiqueur"]["raison_sociale"] = None
    rapport = _rapport(session, dpe_payload(), brut=brut)
    assert confiance_par_champ(session, rapport)["diagnostiqueur.raison_sociale"].niveau == "sure"


def test_standardisation_ou_correction_manuelle_ne_sont_pas_des_alias(session, ref):
    # A built-in standardisation (spaces) is not a learnt correction.
    brut = dpe_payload(diagnostiqueur__raison_sociale="Diagnostics   Hirondelle")
    # A value differing without any alias (e.g. typed by a reviewer) is not one either.
    brut["bien"]["ville"] = "Autreville"
    conf = confiance_par_champ(session, _rapport(session, dpe_payload(), brut=brut))
    assert conf["diagnostiqueur.raison_sociale"].niveau == "sure"
    assert conf["bien.ville"].niveau == "sure"


@pytest.mark.parametrize("sortie", ["", "pas du JSON", "[1, 2]"])
def test_sortie_brute_illisible_ignoree(session, ref, sortie):
    rapport = _rapport(session, dpe_payload())
    rapport.sortie_brute = sortie
    assert confiance_par_champ(session, rapport)["bien.ville"].niveau == "sure"


def test_incoherence_douteuse(session, ref):
    conf = confiance_par_champ(
        session, _rapport(session, dpe_payload(resultat__classe_energie="B"))
    )
    for champ in ("resultat.classe_energie", "resultat.consommation_energie"):
        assert conf[champ].niveau == "douteuse"
        assert conf[champ].raisons[-1] == (
            "incohérente avec le reste du rapport : classe énergie ↔ consommation "
            "(230 kWh/m²/an correspond à D, classe écrite B)"
        )
    assert conf["resultat.classe_ges"].niveau == "sure"


def test_date_incoherente_douteuse(session, ref):
    payload = dpe_payload(date_rapport="2024-03-01")
    conf = confiance_par_champ(session, _rapport(session, payload))
    assert conf["date_rapport"].niveau == "douteuse"
    assert "date du rapport ≥ date de visite" in conf["date_rapport"].raisons[-1]


def test_peu_plausible_douteuse(session, ref):
    payload = dpe_payload(bien__surface={"valeur": 5000.0, "unite": "m²"})
    surface = confiance_par_champ(session, _rapport(session, payload))["bien.surface"]
    assert surface.niveau == "douteuse"
    assert "valeur peu plausible : surface (5000 hors [8, 3000])" in surface.raisons
    # Also off the reference: both reasons are kept, the worst level wins.
    assert any(r.startswith("en désaccord avec la base de référence") for r in surface.raisons)


def test_hors_liste_a_verifier(session, ref):
    payload = elec_payload()
    payload["resultat"]["points_controle"][1]["resultat"] = "AUTRE: illisible en partie"
    conf = confiance_par_champ(session, _rapport(session, payload))
    point = conf["resultat.points_controle[1].resultat"]
    assert point.niveau == "a_verifier"
    assert RAISON_HORS_LISTE in point.raisons
    assert conf["resultat.points_controle[0].resultat"].niveau == "sure"
    assert conf["resultat.points_controle[1].localisation"].niveau == "sure"


def test_rapport_pas_encore_score(session, ref):
    conf = confiance_par_champ(session, _rapport(session, dpe_payload(), scored=False))
    assert conf["bien.ville"].niveau == "a_verifier"
    assert RAISON_NON_SCORE in conf["bien.ville"].raisons


def test_ancienne_evaluation_sans_champs(session, ref):
    rapport = _rapport(session, dpe_payload(resultat__classe_energie="B"))
    ancienne = copy.deepcopy(rapport.evaluation)
    assert ancienne is not None
    for critere in ancienne["criteres"]:
        for check in critere["checks"]:
            check.pop("champs", None)
    rapport.evaluation = ancienne
    # Without ``champs`` the checks cannot be tied to a field: no invented blame.
    assert confiance_par_champ(session, rapport)["resultat.classe_energie"].niveau == "sure"


def test_chemins_comme_positions():
    payload = elec_payload()
    payload["alertes"] = ["x"]
    payload["resultat"]["etiquettes"] = ["a", None, ""]
    chemins = champs_valeurs(payload)
    assert chemins["resultat.points_controle[1].resultat"] == "ANOMALIE"
    assert chemins["bien.surface"] == {"valeur": 64.0, "unite": "m²"}
    assert chemins["resultat.etiquettes[0]"] == "a"
    assert "resultat.etiquettes[1]" not in chemins
    assert "extrait_justificatif" in chemins
    assert "alertes" not in chemins


def test_to_dict():
    assert Confiance("douteuse", ["x"]).to_dict() == {"niveau": "douteuse", "raisons": ["x"]}


def test_une_seule_requete(session, ref, engine):
    from sqlalchemy import event

    rapport = _rapport(session, dpe_payload())
    requetes: list[str] = []

    def compter(*args: Any) -> None:
        requetes.append(str(args[2]))

    event.listen(engine, "before_cursor_execute", compter)
    try:
        confiance_par_champ(session, rapport)
    finally:
        event.remove(engine, "before_cursor_execute", compter)
    assert len(requetes) == 1
    assert "alias" in requetes[0]
    assert not any("ref_" in q for q in requetes)
