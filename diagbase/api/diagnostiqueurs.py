"""Duplicate diagnosticians in the administration (issue #89).

Thin layer over ``diagbase.doublons_diagnostiqueurs``: the detection, the preview and the merge
live there. Administrators only (checked here, on every call). A merge is never automatic: the
body must say ``confirme: true`` (the screen sends it after the preview), otherwise 400. The
undo is the generic ``POST /api/admin/fusions/{id}/annuler``.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from diagbase import doublons_diagnostiqueurs as dd
from diagbase.auth import CurrentUser, admin
from diagbase.db import get_session

router = APIRouter(prefix="/api/admin/diagnostiqueurs", tags=["exploitation"])


class MembreDiagnostiqueur(BaseModel):
    id: int
    raison_sociale: str
    numero_certification: str
    organisme_certificateur: str | None
    nb_diagnostics: int


class GroupeDiagnostiqueurs(BaseModel):
    cle: str
    membres: list[MembreDiagnostiqueur]
    cible_suggeree_id: int  # a suggestion: the administrator chooses


class DoublonsDiagnostiqueurs(BaseModel):
    nb_groupes: int
    groupes: list[GroupeDiagnostiqueurs]


class ApercuDiagnostiqueurs(BaseModel):
    source: MembreDiagnostiqueur
    cible: MembreDiagnostiqueur
    doublon_probable: bool
    diagnostics_deplaces: int
    diagnostics_fusionnes: int
    champs_completes: list[str]
    avertissements: list[str]


class FusionDiagnostiqueursIn(BaseModel):
    source_id: int
    cible_id: int
    confirme: bool = False


class ResultatFusionDiagnostiqueurs(BaseModel):
    deplaces: int
    fusionnes: int
    fusion_id: int  # entry of the merge history, to undo it


@router.get("/doublons")
def lister_doublons(
    session: Session = Depends(get_session), _u: CurrentUser = Depends(admin)
) -> DoublonsDiagnostiqueurs:
    groupes = dd.detecter_doublons(session)
    return DoublonsDiagnostiqueurs(
        nb_groupes=len(groupes),
        groupes=[GroupeDiagnostiqueurs.model_validate(g, from_attributes=True) for g in groupes],
    )


@router.get("/fusion-apercu")
def apercu(
    source_id: int,
    cible_id: int,
    session: Session = Depends(get_session),
    _u: CurrentUser = Depends(admin),
) -> ApercuDiagnostiqueurs:
    """What the merge would do. Changes nothing."""
    try:
        res = dd.apercu_fusion(session, source_id, cible_id)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    return ApercuDiagnostiqueurs.model_validate(res, from_attributes=True)


@router.post("/fusionner")
def fusionner(
    body: FusionDiagnostiqueursIn,
    session: Session = Depends(get_session),
    user: CurrentUser = Depends(admin),
) -> ResultatFusionDiagnostiqueurs:
    try:
        res = dd.fusionner_diagnostiqueurs(
            session, body.source_id, body.cible_id, user.login, confirme=body.confirme
        )
    except ValueError as exc:  # FusionNonConfirmee is a ValueError too
        session.rollback()
        raise HTTPException(400, str(exc)) from exc
    session.commit()
    return ResultatFusionDiagnostiqueurs.model_validate(res)
