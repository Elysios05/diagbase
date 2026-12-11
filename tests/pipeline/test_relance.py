"""Manual restart of a report in ERROR (issue #38)."""

from __future__ import annotations

import json

import pytest
from sqlalchemy import select

from diagbase import models as m
from diagbase.models import Statut
from diagbase.pipeline.depot import deposit
from diagbase.pipeline.relance import RelanceRefusee, restart_from_error
from diagbase.pipeline.states import TRANSITIONS, can_transition
from tests.factories import pdf_bytes


def _in_error(session, settings):
    rapport = deposit(session, "e.pdf", pdf_bytes("e"), "alice", settings).rapport
    rapport.statut = Statut.ERROR.value
    rapport.retry_structure, rapport.retry_donnees = 2, 1
    rapport.message_erreur = "échec du versement"
    session.commit()
    return rapport


def test_transition_error_to_discovered_is_in_contract():
    assert can_transition(Statut.ERROR, Statut.DISCOVERED)
    assert TRANSITIONS[Statut.ERROR] == {Statut.VALIDATED, Statut.DISCOVERED}


def test_admin_restart_resets_and_journals(session, settings):
    rapport = _in_error(session, settings)
    restart_from_error(session, rapport, "ada", "admin", "  base rétablie  ")
    session.commit()
    assert rapport.statut == Statut.DISCOVERED.value
    assert rapport.retry_structure == rapport.retry_donnees == 0
    assert rapport.message_erreur is None
    entry = session.scalars(
        select(m.Journal).where(m.Journal.evenement == "relance_manuelle")
    ).one()
    assert (entry.acteur, entry.etat_avant, entry.etat_apres) == ("ada", "ERROR", "DISCOVERED")
    assert json.loads(entry.detail) == {
        "motif": "base rétablie",
        "erreur_precedente": "échec du versement",
    }


@pytest.mark.parametrize("motif", ["", "   "])
def test_reason_required(session, settings, motif):
    rapport = _in_error(session, settings)
    with pytest.raises(RelanceRefusee, match="motif"):
        restart_from_error(session, rapport, "ada", "admin", motif)
    assert rapport.statut == Statut.ERROR.value


@pytest.mark.parametrize("role", ["lecteur", "relecteur"])
def test_non_admin_refused(session, settings, role):
    rapport = _in_error(session, settings)
    with pytest.raises(RelanceRefusee, match="administrateur"):
        restart_from_error(session, rapport, "bob", role, "motif")
    assert rapport.statut == Statut.ERROR.value


def test_only_error_reports(session, settings):
    rapport = deposit(session, "n.pdf", pdf_bytes("n"), "alice", settings).rapport
    with pytest.raises(RelanceRefusee, match=r"seul un rapport en erreur .*« Déposé »"):
        restart_from_error(session, rapport, "ada", "admin", "motif")
