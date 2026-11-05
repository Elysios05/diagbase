"""Human review endpoints (Relecteur)."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from diagbase import models as m
from diagbase.api.rapports import rapport_summary
from diagbase.auth import CurrentUser, relecteur
from diagbase.config import get_settings
from diagbase.db import get_session, session_factory
from diagbase.review import service as rv

router = APIRouter(prefix="/api/revue", tags=["revue"])


class DecisionIn(BaseModel):
    champ: str
    choix: rv.Choix
    valeur_ia: str | None = None
    valeur_reference: str | None = None
    valeur_saisie: Any = None


class DecisionsIn(BaseModel):
    decisions: list[DecisionIn] = Field(default_factory=list)


class RejetIn(BaseModel):
    motif: str = Field(min_length=3)


def _http(exc: rv.RevueError) -> HTTPException:
    return HTTPException(409 if isinstance(exc, rv.RevueVerrouillee) else 400, str(exc))


@router.get("")
def file_de_revue(
    session: Session = Depends(get_session), _u: CurrentUser = Depends(relecteur)
) -> dict[str, Any]:
    rows = session.scalars(
        select(m.Rapport)
        .where(m.Rapport.statut == m.Statut.REVIEW_REQUIRED.value)
        .order_by(m.Rapport.maj_le)
    ).all()
    return {"rapports": [rapport_summary(r) for r in rows]}


@router.get("/{rapport_id}")
def ecran(
    rapport_id: int, session: Session = Depends(get_session), _u: CurrentUser = Depends(relecteur)
) -> dict[str, Any]:
    r = session.get(m.Rapport, rapport_id)
    if r is None:
        raise HTTPException(404, f"Rapport n° {rapport_id} introuvable.")
    return rv.review_screen(session, r)


@router.post("/{rapport_id}/verrou")
def verrouiller(
    rapport_id: int, session: Session = Depends(get_session), user: CurrentUser = Depends(relecteur)
) -> dict[str, str]:
    try:
        rv.acquire_lock(session, rapport_id, user.login, get_settings())
    except rv.RevueError as exc:
        raise _http(exc) from exc
    return {"verrou_par": user.login}


@router.delete("/{rapport_id}/verrou")
def deverrouiller(
    rapport_id: int, session: Session = Depends(get_session), user: CurrentUser = Depends(relecteur)
) -> dict[str, str]:
    rv.release_lock(session, rapport_id, user.login)
    return {"statut": "libéré"}


@router.post("/{rapport_id}/decisions")
def decider(
    rapport_id: int, body: DecisionsIn, user: CurrentUser = Depends(relecteur)
) -> dict[str, Any]:
    decisions = [rv.Decision(**d.model_dump()) for d in body.decisions]
    try:
        res = rv.apply_decisions(
            session_factory(), rapport_id, user.login, decisions, get_settings()
        )
    except rv.RevueError as exc:
        raise _http(exc) from exc
    return res.__dict__


@router.post("/{rapport_id}/relancer")
def relancer(
    rapport_id: int, session: Session = Depends(get_session), user: CurrentUser = Depends(relecteur)
) -> dict[str, Any]:
    try:
        r = rv.relancer(session, rapport_id, user.login)
    except rv.RevueError as exc:
        raise _http(exc) from exc
    return rapport_summary(r)


@router.post("/{rapport_id}/rejeter")
def rejeter(
    rapport_id: int,
    body: RejetIn,
    session: Session = Depends(get_session),
    user: CurrentUser = Depends(relecteur),
) -> dict[str, Any]:
    try:
        r = rv.rejeter(session, rapport_id, user.login, body.motif)
    except rv.RevueError as exc:
        raise _http(exc) from exc
    return rapport_summary(r)
