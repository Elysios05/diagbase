"""Login / logout (demo accounts; see bootstrap.DEMO_USERS)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from diagbase.auth import COOKIE_NAME, CurrentUser, lecteur, publique
from diagbase.config import get_settings
from diagbase.db import get_session
from diagbase.models import Utilisateur
from diagbase.security import sign_token, verify_password

router = APIRouter(prefix="/api", tags=["authentification"])


class Identifiants(BaseModel):
    login: str
    mot_de_passe: str


@router.post("/connexion")
def connexion(
    body: Identifiants,
    response: Response,
    session: Session = Depends(get_session),
    _u: CurrentUser = Depends(publique),
) -> dict[str, str]:
    user = session.scalar(select(Utilisateur).where(Utilisateur.login == body.login))
    if (
        user is None
        or not user.actif
        or not verify_password(body.mot_de_passe, user.mot_de_passe_hash)
    ):
        raise HTTPException(401, "Identifiant ou mot de passe incorrect.")
    token = sign_token({"sub": user.login}, get_settings().secret_key)
    response.set_cookie(COOKIE_NAME, token, httponly=True, samesite="lax")
    return {"login": user.login, "nom": user.nom, "role": user.role, "jeton": token}


@router.post("/deconnexion")
def deconnexion(response: Response, _u: CurrentUser = Depends(publique)) -> dict[str, str]:
    response.delete_cookie(COOKIE_NAME)
    return {"statut": "déconnecté"}


@router.get("/moi")
def moi(user: CurrentUser = Depends(lecteur)) -> dict[str, object]:
    return {
        "login": user.login,
        "nom": user.nom,
        "role": user.role.value,
        "authentifie": user.authentifie,
    }
