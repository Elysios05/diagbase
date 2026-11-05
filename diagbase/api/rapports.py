"""Reports: deposit, queue, details, source PDF."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from diagbase import models as m
from diagbase.auth import CurrentUser, lecteur, relecteur
from diagbase.config import get_settings
from diagbase.db import get_session
from diagbase.pipeline.depot import DepotRefuse, deposit

router = APIRouter(prefix="/api/rapports", tags=["rapports"])


def rapport_summary(r: m.Rapport) -> dict[str, Any]:
    ev = r.evaluation or {}
    return {
        "id": r.id,
        "fichier": r.fichier_source,
        "statut": r.statut,
        "type": r.type_detecte,
        "score": r.score_qualite,
        "retry_structure": r.retry_structure,
        "retry_donnees": r.retry_donnees,
        "depose_le": r.depose_le.isoformat(timespec="seconds"),
        "depose_par": r.depose_par,
        "maj_le": r.maj_le.isoformat(timespec="seconds") if r.maj_le else None,
        "nb_desaccords": len(ev.get("desaccords", [])),
        "erreurs_bloquantes": ev.get("erreurs_bloquantes", []),
        "verrou_par": r.verrou_par,
        "ocr": r.ocr_utilise,
        "cout_ia": round(r.cout_ia_estime, 5),
        "message": r.message_erreur,
    }


@router.post("")
async def deposer(
    fichiers: list[UploadFile] = File(...),
    session: Session = Depends(get_session),
    user: CurrentUser = Depends(relecteur),
) -> dict[str, Any]:
    settings = get_settings()
    resultats = []
    for f in fichiers:
        content = await f.read()
        try:
            res = deposit(session, f.filename or "rapport.pdf", content, user.login, settings)
            session.commit()
            resultats.append(
                {
                    "fichier": f.filename,
                    "action": res.action,
                    "rapport_id": res.rapport.id,
                    "message": res.message,
                }
            )
        except DepotRefuse as exc:
            session.rollback()
            resultats.append({"fichier": f.filename, "action": "refuse", "message": str(exc)})
    return {"resultats": resultats}


@router.get("")
def lister(
    statut: str | None = None,
    limite: int = 100,
    session: Session = Depends(get_session),
    _u: CurrentUser = Depends(lecteur),
) -> dict[str, Any]:
    q = select(m.Rapport).order_by(m.Rapport.maj_le.desc()).limit(min(limite, 1000))
    if statut:
        q = q.where(m.Rapport.statut == statut)
    counts = dict(
        session.execute(select(m.Rapport.statut, func.count()).group_by(m.Rapport.statut)).all()
    )
    return {
        "compteurs": {s.value: counts.get(s.value, 0) for s in m.Statut},
        "rapports": [rapport_summary(r) for r in session.scalars(q).all()],
    }


def _get(session: Session, rapport_id: int) -> m.Rapport:
    r = session.get(m.Rapport, rapport_id)
    if r is None:
        raise HTTPException(404, f"Rapport n° {rapport_id} introuvable.")
    return r


@router.get("/{rapport_id}")
def detail(
    rapport_id: int, session: Session = Depends(get_session), _u: CurrentUser = Depends(lecteur)
) -> dict[str, Any]:
    r = _get(session, rapport_id)
    journal = session.scalars(
        select(m.Journal).where(m.Journal.rapport_id == r.id).order_by(m.Journal.id)
    ).all()
    return {
        **rapport_summary(r),
        "json_extrait": r.json_extrait,
        "evaluation": r.evaluation,
        "neutralisations": r.neutralisations,
        "journal": [
            {
                "horodatage": j.horodatage.isoformat(timespec="seconds"),
                "evenement": j.evenement,
                "transition": j.transition,
                "acteur": j.acteur,
                "detail": j.detail,
            }
            for j in journal
        ],
    }


@router.get("/{rapport_id}/pdf")
def pdf(
    rapport_id: int, session: Session = Depends(get_session), _u: CurrentUser = Depends(lecteur)
) -> FileResponse:
    r = _get(session, rapport_id)
    path = Path(r.chemin_stockage)
    if not path.exists():
        raise HTTPException(404, "Fichier source introuvable sur le disque.")
    return FileResponse(
        path,
        media_type="application/pdf",
        filename=r.fichier_source,
        content_disposition_type="inline",
    )


@router.get("/{rapport_id}/texte")
def texte(
    rapport_id: int, session: Session = Depends(get_session), _u: CurrentUser = Depends(lecteur)
) -> dict[str, Any]:
    r = _get(session, rapport_id)
    return {"texte": r.texte_pdf or "", "ocr": r.ocr_utilise}
