"""State machine of a report (SPEC §4). Every transition is checked and journaled."""

from __future__ import annotations

from sqlalchemy.orm import Session

from diagbase.models import Journal, Rapport, Statut, utcnow
from diagbase.webhooks import noter_evenement

S = Statut

TRANSITIONS: dict[Statut, frozenset[Statut]] = {
    S.DISCOVERED: frozenset({S.EXTRACTING}),
    # EXTRACTING -> DISCOVERED: watchdog timeout.
    S.EXTRACTING: frozenset({S.EXTRACTED, S.DISCOVERED}),
    # EXTRACTED -> DISCOVERED (retry_structure < max) | REVIEW_REQUIRED (= max).
    S.EXTRACTED: frozenset({S.PARSED, S.DISCOVERED, S.REVIEW_REQUIRED}),
    # PARSED -> VALIDATED | DISCOVERED (retry_donnees < max) | REVIEW_REQUIRED (= max).
    S.PARSED: frozenset({S.VALIDATED, S.DISCOVERED, S.REVIEW_REQUIRED}),
    S.VALIDATED: frozenset({S.COMMITTED, S.ERROR}),
    S.COMMITTED: frozenset({S.ARCHIVED}),
    S.ARCHIVED: frozenset(),
    # Human decision.
    S.REVIEW_REQUIRED: frozenset({S.PARSED, S.DISCOVERED, S.REJECTED}),
    # A rejected report frees its fingerprint: re-depositing the file reopens it.
    S.REJECTED: frozenset({S.DISCOVERED}),
    # Technical failure while committing: retry the commit, or a corrected file replaces it.
    S.ERROR: frozenset({S.VALIDATED, S.DISCOVERED}),
}

IN_PROGRESS = frozenset({S.DISCOVERED, S.EXTRACTING, S.EXTRACTED, S.PARSED, S.VALIDATED})
# A new deposit of the same file replaces and resets these.
REPLACEABLE = frozenset({S.REVIEW_REQUIRED, S.REJECTED, S.ERROR})
TERMINAL = frozenset({S.COMMITTED, S.ARCHIVED})


class TransitionInterdite(RuntimeError):
    pass


def can_transition(source: str, target: str) -> bool:
    return Statut(target) in TRANSITIONS[Statut(source)]


def transition(
    session: Session,
    rapport: Rapport,
    target: Statut,
    acteur: str,
    detail: str | None = None,
    evenement: str = "transition",
) -> None:
    """Move ``rapport`` to ``target`` (in the caller's transaction) and journal it."""
    source = Statut(rapport.statut)
    if target not in TRANSITIONS[source]:
        raise TransitionInterdite(f"transition interdite : {source} → {target}")
    rapport.statut = target.value
    rapport.maj_le = utcnow()
    session.add(
        Journal(
            rapport_id=rapport.id,
            evenement=evenement,
            etat_avant=source.value,
            etat_apres=target.value,
            acteur=acteur,
            detail=detail,
        )
    )
    # Signed webhooks (issue #215): queued in the same transaction, sent by the worker.
    noter_evenement(session, rapport, target)


def journal(
    session: Session, rapport_id: int | None, evenement: str, acteur: str, detail: str
) -> None:
    """Journal an event that is not a state transition (decision, alias, deposit...)."""
    session.add(Journal(rapport_id=rapport_id, evenement=evenement, acteur=acteur, detail=detail))
