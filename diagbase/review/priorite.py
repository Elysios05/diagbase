"""Order of the review queue: which report a reviewer should open first.

Current rule (chosen by Alexandre on 5 Dec, issue #1):

1. **impact** — reports whose disagreement is shared by the most reports first, because one
   alias decision then repairs the whole group (SPEC §6, "N autres rapports corrigés") ;
2. **age** — then the report waiting in review for the longest time ;
3. **id** — stable tie-break.

The rule lives in :func:`cle_priorite` only: to change it, write another key function and pass it
to :func:`file_de_revue` (or replace the default). Everything it needs is in :class:`EntreeFile`.
:func:`rapport_suivant` (behind ``service.next_report``) walks the queue in that same order.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from diagbase import models as m
from diagbase.models import Statut, utcnow
from diagbase.review.service import triage


@dataclass(frozen=True)
class EntreeFile:
    """One report of the review queue, with what a priority rule may look at."""

    rapport_id: int
    impact: int  # reports (this one included) a single decision on its main cause would repair
    en_revue_depuis: datetime
    score: int | None
    nb_erreurs_bloquantes: int
    verrou_par: str | None  # active lock only

    def to_dict(self) -> dict[str, Any]:
        return {
            "rapport_id": self.rapport_id,
            "impact": self.impact,
            "en_revue_depuis": self.en_revue_depuis.isoformat(),
            "score": self.score,
            "nb_erreurs_bloquantes": self.nb_erreurs_bloquantes,
            "verrou_par": self.verrou_par,
        }


CleDePriorite = Callable[[EntreeFile], tuple[Any, ...]]


def cle_priorite(entree: EntreeFile) -> tuple[Any, ...]:
    """Sort key of the current rule: biggest impact, then oldest in review, then lowest id."""
    return (-entree.impact, entree.en_revue_depuis, entree.rapport_id)


def _entered_review(session: Session, ids: list[int]) -> dict[int, datetime]:
    """Last time each report entered REVIEW_REQUIRED, from the transition journal."""
    if not ids:
        return {}
    rows = session.execute(
        select(m.Journal.rapport_id, func.max(m.Journal.horodatage))
        .where(
            m.Journal.rapport_id.in_(ids),
            m.Journal.etat_apres == Statut.REVIEW_REQUIRED.value,
        )
        .group_by(m.Journal.rapport_id)
    ).all()
    return {rid: ts for rid, ts in rows if rid is not None}


def file_de_revue(
    session: Session,
    cle: CleDePriorite = cle_priorite,
    now: datetime | None = None,
) -> list[EntreeFile]:
    """Every report under review, most urgent first according to ``cle``."""
    now = now or utcnow()
    rapports = session.scalars(
        select(m.Rapport).where(m.Rapport.statut == Statut.REVIEW_REQUIRED.value)
    ).all()
    impact: dict[int, int] = {}
    for groupe in triage(session)["groupes"]:
        for rid in groupe["rapports"]:
            impact[rid] = max(impact.get(rid, 0), len(groupe["rapports"]))
    entree_revue = _entered_review(session, [r.id for r in rapports])

    entrees = [
        EntreeFile(
            rapport_id=r.id,
            impact=impact.get(r.id, 1),
            # No journal row (older data): fall back to the upload date.
            en_revue_depuis=entree_revue.get(r.id, r.depose_le),
            score=r.score_qualite,
            nb_erreurs_bloquantes=len((r.evaluation or {}).get("erreurs_bloquantes", [])),
            verrou_par=r.verrou_par
            if r.verrou_par and r.verrou_jusqua and r.verrou_jusqua > now
            else None,
        )
        for r in rapports
    ]
    return sorted(entrees, key=cle)


def rapport_suivant(
    session: Session,
    user: str,
    apres: int | None = None,
    cle: CleDePriorite = cle_priorite,
    now: datetime | None = None,
) -> int | None:
    """Next report for ``user`` in the queue ordered by ``cle`` (see :func:`next_report`).

    Skips reports under an active lock held by someone else; the user's own lock is kept.
    """
    ids = [
        e.rapport_id
        for e in file_de_revue(session, cle=cle, now=now)
        if e.verrou_par in (None, user)
    ]
    if apres is None or apres not in ids:
        return ids[0] if ids else None
    i = ids.index(apres)
    suivants = ids[i + 1 :] + ids[:i]
    return suivants[0] if suivants else None
