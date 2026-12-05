"""Human review endpoints (Relecteur)."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from diagbase import models as m
from diagbase.api.rapports import RapportResume, rapport_summary
from diagbase.auth import CurrentUser, relecteur
from diagbase.config import get_settings
from diagbase.db import get_session, session_factory
from diagbase.pipeline.workers import effective_settings
from diagbase.review import priorite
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


class LotIn(BaseModel):
    champ: str
    valeur_ia: str | None = None
    valeur_reference: str | None = None
    choix: rv.Choix


class ForceIn(BaseModel):
    motif: str = Field(min_length=5)


class EntreeRevue(RapportResume):
    """A report of the review queue, with why it comes at this rank."""

    rang: int  # 1 = to open first
    impact: int  # reports (this one included) one decision on its main cause would repair
    en_revue_depuis: str


class FileRevue(BaseModel):
    """The review queue, most urgent first (rule: ``diagbase.review.priorite``)."""

    regle: str
    rapports: list[EntreeRevue]


class Suivant(BaseModel):
    rapport_id: int | None


class Desaccord(BaseModel):
    champ: str
    valeur_ia: str | None
    valeur_reference: str | None
    critere: str
    message: str
    reference: str | None = None
    extrait: str | None  # exact excerpt of the PDF text around the document's value
    alias_possible: bool  # the "remember the variant" decisions exist for this field


class ChampExtrait(BaseModel):
    champ: str
    valeur: Any
    extrait: str | None
    en_desaccord: bool


class EcranRevue(BaseModel):
    """Data of the review screen (``review.service.review_screen``)."""

    rapport_id: int
    fichier: str
    statut: m.Statut
    raison: str  # "structure" (nothing usable extracted) or "données"
    score: int | None
    retry_structure: int
    retry_donnees: int
    message_erreur: str | None
    erreurs_bloquantes: list[str]
    criteres: list[dict[str, Any]]
    penalites: list[dict[str, Any]]
    desaccords: list[Desaccord]
    champs: list[ChampExtrait]
    extrait_justificatif: str | None
    alertes: list[str]
    verrou_par: str | None
    choix: dict[str, str]


class Verrou(BaseModel):
    verrou_par: str


class ResultatRevue(BaseModel):
    """Outcome of a decision: stage 1 always done; stage 2 (propagation) may have failed."""

    rapport_id: int
    statut: str
    decisions: int
    alias_crees: list[str]
    autres_corriges: int
    autres_sortis_de_revue: int
    propagation_ok: bool
    message: str


REGLE_PRIORITE = (
    "Les rapports dont la cause touche le plus de rapports d'abord (une décision les corrige "
    "tous), puis ceux qui attendent depuis le plus longtemps."
)


def _settings() -> Any:
    with session_factory()() as session:
        return effective_settings(session, get_settings())


def _http(exc: rv.RevueError) -> HTTPException:
    return HTTPException(409 if isinstance(exc, rv.RevueVerrouillee) else 400, str(exc))


@router.get("")
def file_de_revue(
    session: Session = Depends(get_session), _u: CurrentUser = Depends(relecteur)
) -> FileRevue:
    entrees = priorite.file_de_revue(session)
    rapports = {
        r.id: r
        for r in session.scalars(
            select(m.Rapport).where(m.Rapport.id.in_([e.rapport_id for e in entrees]))
        )
    }
    return FileRevue(
        regle=REGLE_PRIORITE,
        rapports=[
            EntreeRevue(
                **rapport_summary(rapports[e.rapport_id]),
                rang=rang,
                impact=e.impact,
                en_revue_depuis=e.en_revue_depuis.isoformat(timespec="seconds"),
            )
            for rang, e in enumerate(entrees, start=1)
        ],
    )


@router.get("/triage")
def triage(
    session: Session = Depends(get_session), _u: CurrentUser = Depends(relecteur)
) -> dict[str, Any]:
    return rv.triage(session)


@router.post("/lot")
def decision_par_lot(body: LotIn, user: CurrentUser = Depends(relecteur)) -> dict[str, Any]:
    try:
        return rv.decide_group(
            session_factory(),
            body.champ,
            body.valeur_ia,
            body.valeur_reference,
            body.choix,
            user.login,
            _settings(),
        )
    except rv.RevueError as exc:
        raise _http(exc) from exc


@router.get("/suivant")
def suivant(
    apres: int | None = None,
    session: Session = Depends(get_session),
    user: CurrentUser = Depends(relecteur),
) -> Suivant:
    return Suivant(rapport_id=rv.next_report(session, user.login, apres))


@router.get("/{rapport_id}")
def ecran(
    rapport_id: int, session: Session = Depends(get_session), _u: CurrentUser = Depends(relecteur)
) -> EcranRevue:
    r = session.get(m.Rapport, rapport_id)
    if r is None:
        raise HTTPException(404, f"Rapport n° {rapport_id} introuvable.")
    return EcranRevue.model_validate(rv.review_screen(session, r))


@router.post("/{rapport_id}/verrou")
def verrouiller(
    rapport_id: int,
    reprendre: bool = False,
    session: Session = Depends(get_session),
    user: CurrentUser = Depends(relecteur),
) -> Verrou:
    try:
        rv.acquire_lock(session, rapport_id, user.login, get_settings(), reprendre=reprendre)
    except rv.RevueError as exc:
        raise _http(exc) from exc
    return Verrou(verrou_par=user.login)


@router.delete("/{rapport_id}/verrou")
def deverrouiller(
    rapport_id: int, session: Session = Depends(get_session), user: CurrentUser = Depends(relecteur)
) -> dict[str, str]:
    rv.release_lock(session, rapport_id, user.login)
    return {"statut": "libéré"}


@router.post("/{rapport_id}/decisions")
def decider(
    rapport_id: int, body: DecisionsIn, user: CurrentUser = Depends(relecteur)
) -> ResultatRevue:
    decisions = [rv.Decision(**d.model_dump()) for d in body.decisions]
    try:
        res = rv.apply_decisions(session_factory(), rapport_id, user.login, decisions, _settings())
    except rv.RevueError as exc:
        raise _http(exc) from exc
    return ResultatRevue.model_validate(res.__dict__)


@router.post("/{rapport_id}/forcer")
def forcer(
    rapport_id: int, body: ForceIn, user: CurrentUser = Depends(relecteur)
) -> dict[str, Any]:
    try:
        res = rv.force_validate(session_factory(), rapport_id, user.login, body.motif, _settings())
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
