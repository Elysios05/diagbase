"""Silent-worker alert (issue #35).

Pure reading of the heartbeats stored in ``parametres``: no network, no e-mail. The
dashboard reads the result; the clock is injected so tests need no real time.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from diagbase import models as m
from diagbase.models import utcnow
from diagbase.pipeline.workers import HEARTBEAT_KEY

# Runtime parameter (table ``parametres``), in minutes. Absent or invalid = default.
DELAI_KEY = "alerte_worker_delai_minutes"
DEFAULT_DELAY_MINUTES = 5


@dataclass(frozen=True)
class AlerteWorker:
    worker: str
    dernier_battement: datetime | None  # None = never seen
    silence_secondes: int | None
    message: str


def alert_delay_minutes(session: Session) -> int:
    row = session.get(m.Parametre, DELAI_KEY)
    try:
        value = int(row.valeur) if row else DEFAULT_DELAY_MINUTES
    except ValueError:
        return DEFAULT_DELAY_MINUTES
    return value if value > 0 else DEFAULT_DELAY_MINUTES


def _duree(secondes: int) -> str:
    minutes = secondes // 60
    if minutes < 1:
        return f"{secondes} secondes"
    if minutes < 120:
        return f"{minutes} minute{'s' if minutes > 1 else ''}"
    return f"{minutes // 60} heures"


def silent_workers(
    session: Session, now: Callable[[], datetime] = utcnow, delay_minutes: int | None = None
) -> list[AlerteWorker]:
    """Workers whose last heartbeat is older than the delay (default: the stored parameter).

    Heartbeats are the ``worker_battement`` key and any ``worker_battement:<name>`` key.
    No heartbeat at all is reported once, as a worker never seen.
    """
    delay = delay_minutes if delay_minutes is not None else alert_delay_minutes(session)
    current = now()
    rows = session.scalars(
        select(m.Parametre).where(
            (m.Parametre.cle == HEARTBEAT_KEY) | m.Parametre.cle.like(f"{HEARTBEAT_KEY}:%")
        )
    ).all()
    if not rows:
        return [
            AlerteWorker(
                "worker",
                None,
                None,
                "Aucun worker n'a encore donné signe de vie : le traitement automatique "
                "n'est peut-être pas démarré.",
            )
        ]
    alerts: list[AlerteWorker] = []
    for row in sorted(rows, key=lambda r: r.cle):
        name = row.cle.partition(":")[2] or "worker"
        try:
            last = datetime.fromisoformat(row.valeur)
        except ValueError:
            alerts.append(
                AlerteWorker(name, None, None, f"Le battement du worker « {name} » est illisible.")
            )
            continue
        silence = int((current - last).total_seconds())
        if silence > delay * 60:
            alerts.append(
                AlerteWorker(
                    name,
                    last,
                    silence,
                    f"Le worker « {name} » ne donne plus signe de vie depuis {_duree(silence)} "
                    f"(seuil : {delay} minutes).",
                )
            )
    return alerts
