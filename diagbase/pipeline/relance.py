"""Manual restart of a report stuck in ERROR (issue #38).

ERROR is never left automatically. An administrator may send the report back to DISCOVERED,
with a mandatory reason; the journal keeps who, when and why (event ``relance_manuelle``).
Retry counters and previous AI output are reset. The transition ERROR -> DISCOVERED already
exists in ``states.TRANSITIONS``. The caller commits.
"""

from __future__ import annotations

import json

from sqlalchemy.orm import Session

from diagbase import models as m
from diagbase.historique import noter_differences
from diagbase.models import Role, SourceChangement, Statut
from diagbase.pipeline.depot import LIBELLES_STATUT, _reset
from diagbase.pipeline.states import transition

EVENT = "relance_manuelle"


class RelanceRefusee(ValueError):
    """The restart is refused (not an administrator, wrong state, missing reason)."""


def restart_from_error(
    session: Session, rapport: m.Rapport, acteur: str, role: str, motif: str
) -> None:
    """Send an ERROR report back to DISCOVERED. Administrators only, reason required."""
    if Role(role) != Role.ADMIN:
        raise RelanceRefusee("seul un administrateur peut relancer un rapport en erreur")
    if Statut(rapport.statut) != Statut.ERROR:
        raise RelanceRefusee(
            "seul un rapport en erreur peut être relancé "
            f"(celui-ci est « {LIBELLES_STATUT[Statut(rapport.statut)]} »)"
        )
    motif = (motif or "").strip()
    if not motif:
        raise RelanceRefusee("le motif de la relance est obligatoire")
    detail = json.dumps(
        {"motif": motif, "erreur_precedente": rapport.message_erreur}, ensure_ascii=False
    )
    noter_differences(
        session,
        rapport.id,
        rapport.json_extrait,
        None,
        source=SourceChangement.RELANCE,
        utilisateur=acteur,
        motif=f"relance après erreur : {motif}",
    )
    _reset(rapport)  # counters back to zero; the journal keeps the previous error
    transition(session, rapport, Statut.DISCOVERED, acteur, detail, EVENT)
