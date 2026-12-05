"""Health check."""

from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy import text
from sqlalchemy.orm import Session

from diagbase import __version__
from diagbase.auth import CurrentUser, publique
from diagbase.db import get_session
from diagbase.models import Parametre

router = APIRouter(tags=["exploitation"])


@router.get("/api/health")
def health(
    session: Session = Depends(get_session), _u: CurrentUser = Depends(publique)
) -> dict[str, object | None]:
    session.execute(text("SELECT 1"))
    beat = session.get(Parametre, "worker_battement")
    return {
        "statut": "ok",
        "version": __version__,
        "worker_dernier_battement": beat.valeur if beat else None,
    }
