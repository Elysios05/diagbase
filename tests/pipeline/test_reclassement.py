"""Reclassify a wrongly typed report (issue #37)."""

from __future__ import annotations

import json

import pytest
from sqlalchemy import select

from diagbase import models as m
from diagbase.db import session_factory
from diagbase.extraction import service as extraction_service
from diagbase.models import Statut
from diagbase.pipeline import workers
from diagbase.pipeline.depot import deposit
from diagbase.pipeline.reclassement import ReclassementRefuse, forced_type, reclassify
from tests.factories import FakeExtraction, add_reference, dpe_payload, pdf_bytes


class ForcingFake(FakeExtraction):
    """Records the forced type received from the worker."""

    def __init__(self) -> None:
        super().__init__()
        self.forced: list[str | None] = []

    def __call__(self, path, settings, tentative=0, type_force=None, domaine=None):  # type: ignore[no-untyped-def]
        self.forced.append(type_force)
        return super().__call__(path, settings, tentative)


@pytest.fixture
def fake(monkeypatch):
    f = ForcingFake()
    monkeypatch.setattr(extraction_service, "run_extraction", f)
    return f


def _in_review(session, settings, fake, marker="r1"):
    add_reference(session)
    fake.queue(marker, dpe_payload())
    rapport = deposit(session, f"{marker}.pdf", pdf_bytes(marker), "alice", settings).rapport
    rapport.type_detecte = "DPE"
    rapport.statut = Statut.REVIEW_REQUIRED.value
    session.commit()
    return rapport


def test_reclassify_back_to_discovered_and_journaled(session, settings, fake):
    rapport = _in_review(session, settings, fake)
    reclassify(session, rapport, "AMIANTE", "bob", "c'était un amiante")
    session.commit()
    assert rapport.statut == Statut.DISCOVERED.value
    assert rapport.retry_structure == rapport.retry_donnees == 0
    entry = session.scalars(select(m.Journal).where(m.Journal.evenement == "reclassement")).one()
    assert (entry.acteur, entry.etat_avant, entry.etat_apres) == (
        "bob",
        "REVIEW_REQUIRED",
        "DISCOVERED",
    )
    assert entry.horodatage is not None
    assert json.loads(entry.detail) == {
        "ancien_type": "DPE",
        "nouveau_type": "AMIANTE",
        "motif": "c'était un amiante",
    }


def test_history_is_kept_across_two_reclassifications(session, settings, fake):
    rapport = _in_review(session, settings, fake)
    n_before = len(session.scalars(select(m.Journal)).all())
    reclassify(session, rapport, "AMIANTE", "bob")
    rapport.statut = Statut.ERROR.value
    reclassify(session, rapport, "PLOMB", "bob")
    session.commit()
    assert len(session.scalars(select(m.Journal)).all()) == n_before + 2
    assert forced_type(session, rapport.id) == "PLOMB"


def test_refused_outside_review_or_error(session, settings, fake):
    rapport = _in_review(session, settings, fake)
    rapport.statut = Statut.COMMITTED.value
    with pytest.raises(ReclassementRefuse):
        reclassify(session, rapport, "AMIANTE", "bob")
    rapport.statut = Statut.REVIEW_REQUIRED.value
    with pytest.raises(ReclassementRefuse):
        reclassify(session, rapport, "PAS_UN_TYPE", "bob")
    assert rapport.statut == Statut.REVIEW_REQUIRED.value


def test_extraction_receives_forced_type(session, settings, fake):
    rapport = _in_review(session, settings, fake)
    rid = rapport.id
    reclassify(session, rapport, "AMIANTE", "bob")
    session.commit()
    sf = session_factory()
    assert workers.extract_one(sf, rid, settings)
    assert fake.forced == ["AMIANTE"]


def test_no_forced_type_without_reclassification(session, settings, fake):
    add_reference(session)
    fake.queue("x", dpe_payload())
    rapport = deposit(session, "x.pdf", pdf_bytes("x"), "alice", settings).rapport
    session.commit()
    rid = rapport.id
    sf = session_factory()
    workers.extract_one(sf, rid, settings)
    assert fake.forced == [None]
