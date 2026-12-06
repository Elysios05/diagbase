"""Silent-worker alert (issue #35), with a simulated clock."""

from __future__ import annotations

from datetime import datetime, timedelta

from sqlalchemy.orm import Session

from diagbase import models as m
from diagbase.pipeline.alerte import DELAI_KEY, alert_delay_minutes, silent_workers

T0 = datetime(2026, 12, 6, 12, 0, 0)


def _beat(session: Session, key: str, at: datetime) -> None:
    session.merge(m.Parametre(cle=key, valeur=at.isoformat(timespec="seconds")))
    session.commit()


def test_recent_heartbeat_gives_no_alert(session: Session) -> None:
    _beat(session, "worker_battement", T0 - timedelta(minutes=2))
    assert silent_workers(session, now=lambda: T0) == []


def test_silent_worker_is_reported_with_a_sentence(session: Session) -> None:
    _beat(session, "worker_battement", T0 - timedelta(minutes=12))
    [alert] = silent_workers(session, now=lambda: T0)
    assert alert.silence_secondes == 720
    assert "depuis 12 minutes" in alert.message
    assert "seuil : 5 minutes" in alert.message


def test_delay_is_a_database_parameter(session: Session) -> None:
    _beat(session, "worker_battement", T0 - timedelta(minutes=12))
    session.merge(m.Parametre(cle=DELAI_KEY, valeur="30"))
    session.commit()
    assert alert_delay_minutes(session) == 30
    assert silent_workers(session, now=lambda: T0) == []
    session.merge(m.Parametre(cle=DELAI_KEY, valeur="n'importe quoi"))
    session.commit()
    assert alert_delay_minutes(session) == 5


def test_only_the_silent_one_among_named_workers(session: Session) -> None:
    _beat(session, "worker_battement:a", T0 - timedelta(seconds=30))
    _beat(session, "worker_battement:b", T0 - timedelta(hours=3))
    [alert] = silent_workers(session, now=lambda: T0)
    assert alert.worker == "b"
    assert "3 heures" in alert.message


def test_no_heartbeat_at_all_is_reported(session: Session) -> None:
    [alert] = silent_workers(session, now=lambda: T0)
    assert alert.dernier_battement is None
    assert "Aucun worker" in alert.message
