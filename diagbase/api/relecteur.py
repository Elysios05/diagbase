"""What waits for a reviewer: the counter shown in the header (issue #25).

No external channel (e-mail, browser notification): only the number, on every screen.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy.orm import Session

from diagbase.auth import CurrentUser, relecteur
from diagbase.db import get_session
from diagbase.review import priorite

router = APIRouter(prefix="/api/relecteur", tags=["revue"])


class AttenteRelecteur(BaseModel):
    en_revue: int  # reports waiting in review
    disponibles: int  # of which not opened by a colleague (the caller's own lock counts)
    verrouilles: int  # of which opened by a colleague


@router.get("/attente")
def attente(
    session: Session = Depends(get_session), user: CurrentUser = Depends(relecteur)
) -> AttenteRelecteur:
    file = priorite.file_de_revue(session)
    verrouilles = sum(1 for e in file if e.verrou_par not in (None, user.login))
    return AttenteRelecteur(
        en_revue=len(file), disponibles=len(file) - verrouilles, verrouilles=verrouilles
    )
