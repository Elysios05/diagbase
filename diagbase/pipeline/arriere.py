"""Large backlog handling: priorities, controlled throughput, measurable progress (issue #36).

- **Priorities**: a report deposited by a person (page, API) goes before the backlog fed by
  automatic sources (watched folder, demo). A share of every batch stays reserved for the
  backlog so that it never starves, even under a constant flow of new deposits.
- **Throughput**: an optional cap on the number of extractions *started* per minute (the
  costly step: AI calls). It is counted from the journal, so it holds across restarts and
  across several worker processes.
- **Progress**: counts by state, recent throughput and an estimated time to drain the queue.

Restart after a stop needs nothing specific: every stage is one transaction, and the watchdog
puts back in the queue the extractions interrupted by the stop.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from diagbase import models as m
from diagbase.models import Statut, utcnow
from diagbase.pipeline.states import IN_PROGRESS

# Deposits made by a program, not by a person: they form the backlog.
AUTOMATIC_SOURCES = frozenset({"dossier-surveille", "demo", "benchmark"})
# Share of each extraction batch kept for the backlog (anti-starvation).
BACKLOG_SHARE = 0.25
# Runtime parameter (table ``parametres``): max extractions started per minute; absent or 0
# means no cap.
DEBIT_KEY = "debit_extractions_minute"

S = Statut
DONE = frozenset({S.COMMITTED, S.ARCHIVED, S.REJECTED})
WAITING_FOR_HUMAN = frozenset({S.REVIEW_REQUIRED, S.ERROR})


def is_backlog(depose_par: str) -> bool:
    return depose_par in AUTOMATIC_SOURCES


def claim_discovered(session: Session, limit: int) -> list[int]:
    """Ids of DISCOVERED reports to extract next, priority deposits first.

    Within each class the order is first in, first out. ``BACKLOG_SHARE`` of the batch (at
    least one slot) goes to the backlog when it is not empty; unused slots of either class
    go to the other one.
    """
    if limit <= 0:
        return []
    from_backlog = m.Rapport.depose_par.in_(AUTOMATIC_SOURCES)
    base = (
        select(m.Rapport.id)
        .where(m.Rapport.statut == S.DISCOVERED.value)
        .order_by(m.Rapport.id)
        .limit(limit)
        .with_for_update(skip_locked=True)
    )
    priority = list(session.scalars(base.where(~from_backlog)).all())
    backlog = list(session.scalars(base.where(from_backlog)).all())

    reserved = min(len(backlog), max(1, int(limit * BACKLOG_SHARE)))
    chosen = priority[: limit - reserved]
    chosen += backlog[: limit - len(chosen)]
    return chosen


def debit_max(session: Session) -> int | None:
    """Administrator's cap on extractions started per minute (``None`` = no cap)."""
    row = session.get(m.Parametre, DEBIT_KEY)
    if row is None:
        return None
    try:
        value = int(row.valeur)
    except ValueError:
        return None
    return value if value > 0 else None


def extractions_started_since(session: Session, since: datetime) -> int:
    query = (
        select(func.count())
        .select_from(m.Journal)
        .where(
            m.Journal.horodatage >= since,
            m.Journal.etat_avant == S.DISCOVERED.value,
            m.Journal.etat_apres == S.EXTRACTING.value,
        )
    )
    return session.scalar(query) or 0


def extraction_budget(session: Session, batch: int, cap: int | None) -> int:
    """How many extractions this round may start: ``batch``, lowered by the per-minute cap."""
    if cap is None:
        return batch
    started = extractions_started_since(session, utcnow() - timedelta(minutes=1))
    return max(0, min(batch, cap - started))


@dataclass
class Progression:
    par_etat: dict[str, int]
    total: int
    termines: int  # committed, archived or rejected
    en_attente_humaine: int  # review or technical error: the pipeline will not move them
    en_file: int  # still handled by the workers
    debit_par_minute: float  # reports that left the workers' queue, recent average
    reste_minutes: float | None  # ``en_file / debit``; ``None`` when nothing moves

    @property
    def pourcentage(self) -> float:
        """Share of reports the workers are done with (finished or waiting for a person)."""
        if not self.total:
            return 100.0
        return round(100 * (self.total - self.en_file) / self.total, 1)


def progression(session: Session, fenetre_minutes: int = 5) -> Progression:
    """Snapshot of the pipeline: what is done, what is left, how fast it goes."""
    rows = session.execute(select(m.Rapport.statut, func.count()).group_by(m.Rapport.statut)).all()
    par_etat = {s.value: 0 for s in Statut}
    for statut, count in rows:
        par_etat[statut] = count

    def _sum(states: frozenset[Statut]) -> int:
        return sum(par_etat[s.value] for s in states)

    en_file = _sum(IN_PROGRESS)
    since = utcnow() - timedelta(minutes=fenetre_minutes)
    leaving = [s.value for s in DONE | WAITING_FOR_HUMAN if s is not S.ARCHIVED]
    sorties = (
        session.scalar(
            select(func.count())
            .select_from(m.Journal)
            .where(
                m.Journal.horodatage >= since,
                m.Journal.etat_avant.in_([s.value for s in IN_PROGRESS]),
                m.Journal.etat_apres.in_(leaving),
            )
        )
        or 0
    )
    debit = round(sorties / fenetre_minutes, 1)
    reste = round(en_file / debit, 1) if debit and en_file else (0.0 if not en_file else None)
    return Progression(
        par_etat=par_etat,
        total=sum(par_etat.values()),
        termines=_sum(DONE),
        en_attente_humaine=_sum(WAITING_FOR_HUMAN),
        en_file=en_file,
        debit_par_minute=debit,
        reste_minutes=reste,
    )
