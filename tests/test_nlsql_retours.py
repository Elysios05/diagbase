"""Feedback juste/faux on answers and alias learning (issue #41)."""

from __future__ import annotations

import pytest
from sqlalchemy import select

from diagbase import models as m
from diagbase.config import Settings
from diagbase.nlsql.dictionary import build_value_dictionary
from diagbase.nlsql.retours import (
    RetourError,
    decider_alias,
    enregistrer_retour,
    lister_alias,
    statistiques_retours,
)
from diagbase.nlsql.service import ask
from tests.test_nlsql_executor import donnees  # noqa: F401  (fixture)


def _ask(session, engine, settings, question="DPE à Valbrune"):
    rep = ask(session, engine, question, "lecteur", settings, allow_main_connection_for_tests=True)
    assert rep.requete_id
    return rep


@pytest.fixture
def settings_mock() -> Settings:
    return Settings(ai_provider="mock")


@pytest.mark.usefixtures("donnees")
def test_retour_enregistre_puis_remplace(session, engine, settings_mock):
    rid = _ask(session, engine, settings_mock).requete_id
    enregistrer_retour(session, rid, "lecteur", "faux", "  il manque des lignes ")
    enregistrer_retour(session, rid, "lecteur", "juste")
    rows = session.scalars(select(m.RetourRequete)).all()
    assert len(rows) == 1 and rows[0].verdict == "juste" and rows[0].commentaire is None


@pytest.mark.usefixtures("donnees")
def test_retour_invalide(session, engine, settings_mock):
    rid = _ask(session, engine, settings_mock).requete_id
    with pytest.raises(RetourError):
        enregistrer_retour(session, rid, "lecteur", "peut-être")
    with pytest.raises(RetourError):
        enregistrer_retour(session, 9999, "lecteur", "juste")
    with pytest.raises(RetourError):  # incomplete alias
        enregistrer_retour(session, rid, "lecteur", "faux", alias_colonne="ville")


@pytest.mark.usefixtures("donnees")
def test_statistiques(session, engine, settings_mock):
    assert statistiques_retours(session)["taux_juste"] is None
    r1 = _ask(session, engine, settings_mock).requete_id
    r2 = _ask(session, engine, settings_mock, "combien de DPE").requete_id
    enregistrer_retour(session, r1, "lecteur", "juste")
    enregistrer_retour(session, r2, "lecteur", "faux", "trop peu")
    enregistrer_retour(session, r2, "autre", "faux")
    st = statistiques_retours(session)
    assert (st["total"], st["juste"], st["faux"]) == (3, 1, 2)
    assert st["taux_juste"] == 0.333
    assert st["derniers_faux"][0]["question"] == "combien de DPE"


@pytest.mark.usefixtures("donnees")
def test_alias_propose_puis_valide_enrichit_le_dictionnaire(session, engine, settings_mock):
    rid = _ask(session, engine, settings_mock, "DPE à Valbrune-sur-Mer").requete_id
    enregistrer_retour(
        session,
        rid,
        "lecteur",
        "faux",
        alias_colonne="ville",
        alias_terme="Valbrune-sur-Mer",
        alias_valeur="Valbrune",
    )
    (a,) = lister_alias(session)
    assert a["terme"] == "valbrune sur mer" and a["statut"] == "propose"
    # Proposed only: not used yet.
    assert build_value_dictionary(session)["alias"] == {}
    decider_alias(session, a["id"], True, "admin")
    assert build_value_dictionary(session)["alias"] == {"ville": {"valbrune sur mer": "Valbrune"}}
    rep = _ask(session, engine, settings_mock, "DPE à Valbrune-sur-Mer")
    assert rep.ok and "Valbrune" in (rep.sql or "") and rep.resultat.nb_lignes > 0
    with pytest.raises(RetourError):  # already decided
        decider_alias(session, a["id"], False, "admin")


@pytest.mark.usefixtures("donnees")
def test_alias_refuse_non_utilise(session, engine, settings_mock):
    rid = _ask(session, engine, settings_mock).requete_id
    enregistrer_retour(
        session,
        rid,
        "lecteur",
        "faux",
        alias_colonne="ville",
        alias_terme="Vbr",
        alias_valeur="Valbrune",
    )
    (a,) = lister_alias(session)
    decider_alias(session, a["id"], False, "admin")
    assert build_value_dictionary(session)["alias"] == {}
    assert lister_alias(session) == [] and len(lister_alias(session, None)) == 1


@pytest.mark.usefixtures("donnees")
def test_alias_valeur_inventee_ou_colonne_inconnue_refusee(session, engine, settings_mock):
    rid = _ask(session, engine, settings_mock).requete_id
    for col, val in (("ville", "Nulle-Part"), ("sql", "x")):
        with pytest.raises(RetourError):
            enregistrer_retour(
                session,
                rid,
                "lecteur",
                "faux",
                alias_colonne=col,
                alias_terme="zz",
                alias_valeur=val,
            )
    assert lister_alias(session, None) == []
    assert session.scalars(select(m.RetourRequete)).all() == []
