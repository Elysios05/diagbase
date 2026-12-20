"""Send a wrongly typed report back to extraction with a forced diagnostic type (issue #37).

Allowed from ``REVIEW_REQUIRED`` and ``ERROR`` only (the state machine forbids leaving
``COMMITTED``: a report already filed is corrected through review, not reclassified).
The forced type is kept in the journal (event ``reclassement``, JSON detail), which is also
the history: nothing is deleted, the previous type stays readable. ``forced_type`` returns the
latest one, and the extraction worker passes it to ``run_extraction(type_force=...)``.
"""

from __future__ import annotations

import json

from sqlalchemy import select
from sqlalchemy.orm import Session

from diagbase import models as m
from diagbase.domaines import domain_of_type
from diagbase.historique import noter_differences
from diagbase.models import SourceChangement, Statut
from diagbase.pipeline.depot import _reset
from diagbase.pipeline.states import transition

EVENT = "reclassement"
RECLASSIFIABLE = frozenset({Statut.REVIEW_REQUIRED, Statut.ERROR})


class ReclassementRefuse(ValueError):
    """The report cannot be reclassified (wrong state, unknown type, same type)."""


def reclassify(
    session: Session, rapport: m.Rapport, nouveau_type: str, acteur: str, motif: str | None = None
) -> None:
    """Put ``rapport`` back to DISCOVERED with ``nouveau_type`` forced. The caller commits."""
    statut = Statut(rapport.statut)
    if statut not in RECLASSIFIABLE:
        raise ReclassementRefuse(
            f"un rapport « {statut.value} » ne peut pas être reclassé "
            "(seulement en revue ou en erreur)"
        )
    try:
        domaine = domain_of_type(nouveau_type).code  # any type of any registered domain
    except KeyError:
        raise ReclassementRefuse(f"type de diagnostic inconnu : {nouveau_type}") from None
    code = str(nouveau_type)
    ancien = rapport.type_detecte
    detail = json.dumps(
        {"ancien_type": ancien, "nouveau_type": code, "motif": motif}, ensure_ascii=False
    )
    noter_differences(
        session,
        rapport.id,
        rapport.json_extrait,
        None,
        source=SourceChangement.ADMIN,
        utilisateur=acteur,
        motif=f"reclassé en {code}" + (f" : {motif}" if motif else ""),
    )
    _reset(rapport)  # previous output belongs to the wrong type; the journal keeps the trace
    rapport.type_detecte = None
    rapport.domaine = domaine  # the domain follows the new type (P2-0b)
    transition(session, rapport, Statut.DISCOVERED, acteur, detail, EVENT)


def forced_type(session: Session, rapport_id: int) -> str | None:
    """Type forced by the latest reclassification of this report, if any."""
    detail = session.scalar(
        select(m.Journal.detail)
        .where(m.Journal.rapport_id == rapport_id, m.Journal.evenement == EVENT)
        .order_by(m.Journal.id.desc())
        .limit(1)
    )
    if not detail:
        return None
    try:
        value = json.loads(detail)["nouveau_type"]
    except (json.JSONDecodeError, KeyError, TypeError):
        return None
    return str(value)
