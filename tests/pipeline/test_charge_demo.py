"""Load test on the synthetic demo (issue #36): a backlog dropped at once, a hard stop in the
middle, then a restart. Short by default; ``DIAGBASE_TEST_CHARGE=1000 pytest -m charge``
runs the large version."""

from __future__ import annotations

import os
import time
from datetime import timedelta

import pytest
from sqlalchemy import func, select, update

from diagbase import models as m
from diagbase.db import session_factory
from diagbase.demo_seed import seed_demo
from diagbase.extraction import service as extraction_service
from diagbase.models import Statut, utcnow
from diagbase.pipeline import arriere, workers
from diagbase.pipeline.states import IN_PROGRESS

FINAL = {Statut.COMMITTED.value, Statut.REVIEW_REQUIRED.value, Statut.REJECTED.value}


class ArretBrutal(BaseException):
    pass


def _charge(n, settings, engine, monkeypatch):
    seed_demo(n=n, settings=settings, run_pipeline=False, n_liasses=0)
    sf = session_factory()
    real = extraction_service.run_extraction
    calls = {"n": 0}

    def stops_midway(*args, **kwargs):
        calls["n"] += 1
        if calls["n"] > n // 2:
            raise ArretBrutal
        return real(*args, **kwargs)

    monkeypatch.setattr(extraction_service, "run_extraction", stops_midway)
    debut = time.perf_counter()
    with pytest.raises(ArretBrutal):  # small batches so that some reports finish first
        for _ in range(n):
            workers.run_once(sf, settings, batch=max(2, n // 10))

    # Restart: new connections, the watchdog delay has elapsed.
    engine.dispose()
    monkeypatch.setattr(extraction_service, "run_extraction", real)
    with sf() as s:
        before = arriere.progression(s)
        s.execute(
            update(m.Rapport)
            .where(m.Rapport.statut == Statut.EXTRACTING.value)
            .values(extraction_debut=utcnow() - timedelta(hours=1))
        )
        s.commit()
    workers.run_until_idle(sf, settings, max_rounds=10_000)
    duree = time.perf_counter() - debut

    with sf() as s:
        after = arriere.progression(s)
        statuts = dict(
            s.execute(select(m.Rapport.statut, func.count()).group_by(m.Rapport.statut)).all()
        )
        par_rapport = s.execute(
            select(m.Diagnostic.rapport_id, func.count()).group_by(m.Diagnostic.rapport_id)
        ).all()
        committed = set(
            s.scalars(select(m.Rapport.id).where(m.Rapport.statut == Statut.COMMITTED.value))
        )
        # Each commit is journaled once with the id of the diagnostic it filed.
        versements = s.execute(
            select(m.Journal.rapport_id, m.Journal.detail).where(
                m.Journal.etat_apres == Statut.COMMITTED.value
            )
        ).all()
        ids_diagnostics = set(s.scalars(select(m.Diagnostic.id)))
    versements_ok = [
        (rid, int(detail.split("n° ")[1].split()[0]) in ids_diagnostics)
        for rid, detail in versements
    ]
    return before, after, statuts, dict(par_rapport), committed, versements_ok, duree


def _verifie(n, before, after, statuts, par_rapport, committed, versements):
    assert 0 < before.en_file < n  # the stop happened halfway
    assert after.total == n and after.en_file == 0
    assert set(statuts) <= FINAL, statuts  # nothing stuck, no technical error
    assert not any(statuts.get(s.value) for s in IN_PROGRESS)
    assert statuts.get(Statut.COMMITTED.value, 0) >= n // 2
    # No report lost or filed twice: every committed report was filed exactly once, into a
    # diagnostic that exists. A later report with the same identity key (same property, type,
    # visit date, diagnostician) takes the diagnostic over: it is updated, never duplicated.
    assert sorted(rid for rid, _ in versements) == sorted(committed)
    assert all(ok for _, ok in versements)
    assert set(par_rapport) <= committed
    assert set(par_rapport.values()) == {1}


def test_charge_courte_avec_arret_et_reprise(settings, engine, monkeypatch):
    *resultats, _ = _charge(20, settings, engine, monkeypatch)
    _verifie(20, *resultats)


@pytest.mark.charge
@pytest.mark.skipif(
    not os.environ.get("DIAGBASE_TEST_CHARGE"), reason="DIAGBASE_TEST_CHARGE non défini"
)
def test_charge_demo_complete(settings, engine, monkeypatch):
    n = int(os.environ["DIAGBASE_TEST_CHARGE"])
    *resultats, duree = _charge(n, settings, engine, monkeypatch)
    _verifie(n, *resultats)
    before, _, statuts, *_ = resultats
    print(
        f"\n{n} PDF en {duree:.0f} s ({60 * n / duree:.0f} rapports/min), "
        f"arrêt à {before.pourcentage} %, états finaux : {statuts}"
    )
