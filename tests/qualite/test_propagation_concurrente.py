"""Issue #176: the worker's alias catch-up must not race the propagation of a decision.

The e2e ``test_parcours_react`` failed once in CI with "1 autre(s) rapport(s) corrigé(s)"
instead of 2: the decision commits its alias, then propagates it to the other reports; the
embedded worker (every 0.5 s) saw the new alias in between and fixed one of those reports
itself, so the reviewer was told one report fewer. Here the worker pass is placed exactly in
that window, so the race happens every time.
"""

from __future__ import annotations

from datetime import timedelta

import pytest
from sqlalchemy import select, update

from diagbase import models as m
from diagbase.db import session_factory
from diagbase.extraction import service as extraction_service
from diagbase.models import Statut, utcnow
from diagbase.pipeline import workers
from diagbase.pipeline.depot import deposit
from diagbase.review import service as rv
from diagbase.review.service import Choix, Decision
from tests.factories import FakeExtraction, add_reference, dpe_payload, pdf_bytes

VARIANTE, CANON = "Diag. Hirondelle", "Diagnostics Hirondelle"
CHAMP = "diagnostiqueur.raison_sociale"


@pytest.fixture
def fake(monkeypatch: pytest.MonkeyPatch) -> FakeExtraction:
    f = FakeExtraction()
    monkeypatch.setattr(extraction_service, "run_extraction", f)
    return f


def _three_in_review(session, settings, fake) -> list[int]:  # type: ignore[no-untyped-def]
    add_reference(session)
    ids = []
    for i, mk in enumerate(["c1", "c2", "c3"]):
        p = dpe_payload(date_visite=f"2024-03-{10 + i:02d}")
        p["diagnostiqueur"]["raison_sociale"] = VARIANTE
        fake.queue(mk, p)
        ids.append(deposit(session, f"{mk}.pdf", pdf_bytes(mk), "relecteur", settings).rapport.id)
    session.commit()
    workers.run_until_idle(session_factory(), settings)
    session.expire_all()
    assert [session.get(m.Rapport, i).statut for i in ids] == [Statut.REVIEW_REQUIRED] * 3
    return ids


def _decide(settings, rid: int) -> rv.ResultatRevue:  # type: ignore[no-untyped-def]
    sf = session_factory()
    with sf() as s:
        rv.acquire_lock(s, rid, "relecteur", settings)
    decision = Decision(CHAMP, Choix.REFERENCE_ALIAS, valeur_ia=VARIANTE, valeur_reference=CANON)
    return rv.apply_decisions(sf, rid, "relecteur", [decision], settings)


def test_worker_pass_during_propagation_leaves_the_count_right(
    session, settings, fake, monkeypatch: pytest.MonkeyPatch
) -> None:  # type: ignore[no-untyped-def]
    ids = _three_in_review(session, settings, fake)
    propagate = rv.propagate_aliases
    passes: list[workers.Bilan] = []

    def worker_first(*args, **kwargs):  # type: ignore[no-untyped-def]
        # The alias is committed, the propagation has not started: the worker wakes up.
        passes.append(workers.run_once(session_factory(), settings))
        return propagate(*args, **kwargs)

    monkeypatch.setattr(rv, "propagate_aliases", worker_first)
    res = _decide(settings, ids[0])

    assert passes and "REJEU_ALIAS" not in passes[0].traites  # left to the propagation
    assert (res.autres_corriges, res.autres_sortis_de_revue) == (2, 2)
    assert "2 autre(s) rapport(s) corrigé(s)" in res.message


def test_the_catch_up_still_comes_once_the_propagation_is_over(session, settings, fake) -> None:  # type: ignore[no-untyped-def]
    ids = _three_in_review(session, settings, fake)
    sf = session_factory()
    with sf() as s:
        rv.acquire_lock(s, ids[1], "collegue", settings)  # held: the propagation skips it
    res = _decide(settings, ids[0])
    assert res.autres_corriges == 1
    with sf() as s:
        rv.release_lock(s, ids[1], "collegue")
    # Right after the decision the worker leaves the new alias to the propagation...
    assert workers.run_once(sf, settings).traites.get("REJEU_ALIAS") is None
    # ... and catches up once the propagation bound has passed.
    with sf() as s:
        past = utcnow() - timedelta(seconds=rv.REJEU_ATTENTE_SECONDES + 1)
        s.execute(update(m.Alias).values(cree_le=past))
        s.commit()
    assert workers.run_once(sf, settings).traites.get("REJEU_ALIAS") == 1
    session.expire_all()
    assert session.scalar(select(m.Rapport.statut).where(m.Rapport.id == ids[1])) != (
        Statut.REVIEW_REQUIRED
    )
