"""Backlog handling (issue #36): priorities, throughput cap, progress, restart after a stop."""

from __future__ import annotations

from datetime import timedelta

import pytest
from sqlalchemy import select, update

from diagbase import models as m
from diagbase.db import session_factory
from diagbase.extraction import service as extraction_service
from diagbase.models import Statut, utcnow
from diagbase.pipeline import arriere, workers
from diagbase.pipeline.depot import deposit, scan_inbox
from tests.factories import FakeExtraction, add_reference, dpe_payload, pdf_bytes

S = Statut


@pytest.fixture
def fake(monkeypatch):
    f = FakeExtraction()
    monkeypatch.setattr(extraction_service, "run_extraction", f)
    return f


def _deposit(session, settings, fake, marker, par):
    fake.queue(marker, dpe_payload())
    rapport = deposit(session, f"{marker}.pdf", pdf_bytes(marker), par, settings).rapport
    session.commit()
    return rapport.id


def _backlog(session, settings, fake, n, prefix="a"):
    return [
        _deposit(session, settings, fake, f"{prefix}{i}", "dossier-surveille") for i in range(n)
    ]


def _statut(session, rid):
    session.expire_all()
    rapport = session.get(m.Rapport, rid)
    assert rapport is not None
    return rapport.statut


# --- Priorities ----------------------------------------------------------------------


def test_un_depot_humain_passe_avant_l_arriere(session, settings, fake):
    add_reference(session)
    session.commit()
    backlog = _backlog(session, settings, fake, 30)
    urgent = _deposit(session, settings, fake, "urgent", "relecteur")
    sf = session_factory()
    for _ in range(4):  # one round per stage: extract, parse, validate, commit
        workers.run_once(sf, settings, batch=4)
    assert _statut(session, urgent) == S.COMMITTED
    attente = [rid for rid in backlog if _statut(session, rid) == S.DISCOVERED]
    assert len(attente) == 30 - (3 + 4 + 4 + 4)  # the backlog kept moving meanwhile


def test_part_reservee_a_l_arriere(session, settings, fake):
    backlog = _backlog(session, settings, fake, 10)
    humains = [_deposit(session, settings, fake, f"h{i}", "relecteur") for i in range(10)]
    chosen = arriere.claim_discovered(session, 4)
    assert chosen == humains[:3] + backlog[:1]  # the backlog never starves
    assert arriere.claim_discovered(session, 0) == []


def test_places_inutilisees_donnees_a_l_autre_classe(session, settings, fake):
    backlog = _backlog(session, settings, fake, 6)
    assert arriere.claim_discovered(session, 4) == backlog[:4]
    humain = _deposit(session, settings, fake, "h", "relecteur")
    assert arriere.claim_discovered(session, 4) == [humain, *backlog[:3]]
    assert arriere.is_backlog("demo") and not arriere.is_backlog("relecteur")


# --- Throughput cap --------------------------------------------------------------------


def _set_debit(session, valeur):
    session.merge(m.Parametre(cle=arriere.DEBIT_KEY, valeur=valeur))
    session.commit()


def _extractions_lancees(session):
    return arriere.extractions_started_since(session, utcnow() - timedelta(hours=1))


def test_debit_plafonne_par_minute(session, settings, fake):
    add_reference(session)
    _set_debit(session, "5")
    _backlog(session, settings, fake, 12)
    sf = session_factory()
    workers.run_once(sf, settings, batch=20)
    assert _extractions_lancees(session) == 5
    workers.run_once(sf, settings, batch=20)  # same minute: the cap is reached
    assert _extractions_lancees(session) == 5
    # One minute later the budget is back.
    with sf() as s:
        s.execute(update(m.Journal).values(horodatage=utcnow() - timedelta(minutes=2)))
        s.commit()
    workers.run_once(sf, settings, batch=20)
    assert _extractions_lancees(session) == 10


def test_debit_sans_plafond_ou_invalide(session):
    assert arriere.debit_max(session) is None
    for valeur in ("0", "abc", "-3"):
        _set_debit(session, valeur)
        assert arriere.debit_max(session) is None
    _set_debit(session, "40")
    assert arriere.debit_max(session) == 40
    assert arriere.extraction_budget(session, 20, None) == 20
    assert arriere.extraction_budget(session, 20, 7) == 7


# --- Progress ----------------------------------------------------------------------------


def test_progression_mesurable(session, settings, fake):
    vide = arriere.progression(session)
    assert vide.total == 0 and vide.pourcentage == 100.0 and vide.reste_minutes == 0.0
    add_reference(session)
    session.commit()
    _backlog(session, settings, fake, 8)
    debut = arriere.progression(session)
    assert debut.en_file == 8 and debut.pourcentage == 0.0
    assert debut.debit_par_minute == 0.0 and debut.reste_minutes is None  # nothing moves yet

    sf = session_factory()
    for _ in range(4):
        workers.run_once(sf, settings, batch=5)
    p = arriere.progression(session)
    assert p.total == 8 and p.termines == 5 and p.en_file == 3
    assert p.par_etat[S.COMMITTED.value] == 5
    assert p.pourcentage == 62.5
    assert p.debit_par_minute == 1.0  # 5 reports over the 5-minute window
    assert p.reste_minutes == 3.0


# --- Restart after a stop -----------------------------------------------------------------


class ArretBrutal(BaseException):
    """The process is killed: nothing in the pipeline can catch it."""


def _arret_apres(monkeypatch, n):
    real = extraction_service.run_extraction
    calls = {"n": 0}

    def extraction(*args, **kwargs):
        calls["n"] += 1
        if calls["n"] > n:
            raise ArretBrutal
        return real(*args, **kwargs)

    monkeypatch.setattr(extraction_service, "run_extraction", extraction)
    return real


def _redemarrer(engine, monkeypatch, real):
    """New process: connections dropped, time has passed beyond the watchdog delay."""
    engine.dispose()
    monkeypatch.setattr(extraction_service, "run_extraction", real)
    with session_factory()() as s:
        s.execute(
            update(m.Rapport)
            .where(m.Rapport.statut == S.EXTRACTING.value)
            .values(extraction_debut=utcnow() - timedelta(hours=1))
        )
        s.commit()


def test_reprise_apres_arret_brutal(session, settings, fake, engine, monkeypatch):
    add_reference(session)
    session.commit()
    ids = _backlog(session, settings, fake, 60)
    real = _arret_apres(monkeypatch, 25)
    sf = session_factory()
    with pytest.raises(ArretBrutal):
        workers.run_until_idle(sf, settings)
    assert _statut(session, ids[25]) == S.EXTRACTING  # killed during this extraction

    _redemarrer(engine, monkeypatch, real)
    workers.run_until_idle(sf, settings)
    session.expire_all()
    statuts = {r.statut for r in session.scalars(select(m.Rapport))}
    assert statuts == {S.COMMITTED.value}
    assert fake.calls == 60  # each report extracted once, the interrupted one included
    remis = session.scalars(select(m.Journal).where(m.Journal.acteur == "watchdog")).all()
    assert [j.rapport_id for j in remis] == [ids[25]]


def test_dossier_surveille_reprise_entre_depot_et_rangement(session, settings, fake):
    """Stopped after the deposit was committed but before the file was moved."""
    fake.queue("x", dpe_payload())
    inbox = settings.inbox_dir
    inbox.mkdir(parents=True, exist_ok=True)
    (inbox / "x.pdf").write_bytes(pdf_bytes("x"))
    deposit(session, "x.pdf", pdf_bytes("x"), "dossier-surveille", settings)
    session.commit()

    messages = scan_inbox(session_factory(), settings)
    assert messages == ["« x.pdf » déjà enregistré : rangé."]
    assert (inbox / "traites" / "x.pdf").exists()
    assert not (inbox / "refuses").exists()
