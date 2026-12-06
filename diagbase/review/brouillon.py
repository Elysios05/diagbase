"""Review draft: a reviewer's unsent decisions, kept so an interruption loses nothing.

One draft per (report, reviewer). It is never applied by itself: only ``apply_decisions`` /
``force_validate`` change the data. The draft is erased when the report leaves review.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from diagbase import models as m
from diagbase.models import Statut, utcnow
from diagbase.review.service import Choix, Decision, RevueError


@dataclass
class Brouillon:
    rapport_id: int
    relecteur: str
    decisions: list[Decision]
    maj_le: datetime

    def to_dict(self) -> dict[str, Any]:
        return {
            "rapport_id": self.rapport_id,
            "relecteur": self.relecteur,
            "maj_le": self.maj_le.isoformat(),
            "decisions": [{**asdict(d), "choix": Choix(d.choix).value} for d in self.decisions],
        }


def _verifier(decisions: list[Decision]) -> list[dict[str, Any]]:
    champs: set[str] = set()
    out: list[dict[str, Any]] = []
    for d in decisions:
        if not d.champ or not d.champ.strip():
            raise RevueError("une décision du brouillon n'indique pas de champ")
        if d.champ in champs:
            raise RevueError("le brouillon contient deux décisions pour un même champ")
        champs.add(d.champ)
        try:
            choix = Choix(d.choix)
        except ValueError as exc:
            raise RevueError(f"choix inconnu dans le brouillon : {d.choix}") from exc
        out.append({**asdict(d), "choix": choix.value})
    return out


def enregistrer_brouillon(
    session: Session, rapport_id: int, user: str, decisions: list[Decision]
) -> Brouillon:
    """Create or replace the draft of ``user`` on a report that is still under review.

    An empty list erases the draft. Nothing is applied to the report.
    """
    rapport = session.get(m.Rapport, rapport_id)
    if rapport is None:
        raise RevueError(f"rapport n° {rapport_id} introuvable")
    if rapport.statut != Statut.REVIEW_REQUIRED:
        raise RevueError("seul un rapport en revue peut avoir un brouillon")
    donnees = _verifier(decisions)
    ligne = _ligne(session, rapport_id, user)
    if not donnees:
        if ligne is not None:
            session.delete(ligne)
            session.commit()
        return Brouillon(rapport_id, user, [], utcnow())
    if ligne is None:
        ligne = m.BrouillonRevue(rapport_id=rapport_id, relecteur=user)
        session.add(ligne)
    ligne.decisions = donnees
    ligne.maj_le = utcnow()
    session.commit()
    return _vers_brouillon(ligne)


def lire_brouillon(session: Session, rapport_id: int, user: str) -> Brouillon | None:
    """The draft of ``user`` on this report, or None. A reviewer never sees a colleague's draft."""
    ligne = _ligne(session, rapport_id, user)
    return None if ligne is None else _vers_brouillon(ligne)


def effacer_brouillon(session: Session, rapport_id: int, user: str) -> bool:
    """Erase the draft of ``user``; True if there was one."""
    ligne = _ligne(session, rapport_id, user)
    if ligne is None:
        return False
    session.delete(ligne)
    session.commit()
    return True


def _ligne(session: Session, rapport_id: int, user: str) -> m.BrouillonRevue | None:
    return session.scalars(
        select(m.BrouillonRevue).where(
            m.BrouillonRevue.rapport_id == rapport_id, m.BrouillonRevue.relecteur == user
        )
    ).first()


def _vers_brouillon(ligne: m.BrouillonRevue) -> Brouillon:
    return Brouillon(
        ligne.rapport_id,
        ligne.relecteur,
        [Decision(**{**d, "choix": Choix(d["choix"])}) for d in ligne.decisions],
        ligne.maj_le,
    )
