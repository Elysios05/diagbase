"""Login / logout (demo accounts; see bootstrap.DEMO_USERS)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from diagbase.auth import COOKIE_NAME, CurrentUser, lecteur_mdp_provisoire, publique
from diagbase.config import get_settings
from diagbase.db import get_session
from diagbase.models import Role, Utilisateur
from diagbase.security import sign_token, verify_password

router = APIRouter(prefix="/api", tags=["authentification"])


class Identifiants(BaseModel):
    login: str
    mot_de_passe: str


class Connecte(BaseModel):
    """Answer to a successful login (the session cookie is also set)."""

    login: str
    nom: str
    role: Role
    jeton: str


class Moi(BaseModel):
    """Who is calling: an anonymous visitor is a *lecteur* with ``authentifie`` false."""

    login: str
    nom: str
    role: Role
    authentifie: bool
    mdp_a_changer: bool


@router.post("/connexion")
def connexion(
    body: Identifiants,
    response: Response,
    session: Session = Depends(get_session),
    _u: CurrentUser = Depends(publique),
) -> Connecte:
    user = session.scalar(select(Utilisateur).where(Utilisateur.login == body.login))
    if (
        user is None
        or not user.actif
        or not verify_password(body.mot_de_passe, user.mot_de_passe_hash)
    ):
        raise HTTPException(401, "Identifiant ou mot de passe incorrect.")
    token = sign_token({"sub": user.login}, get_settings().secret_key)
    response.set_cookie(COOKIE_NAME, token, httponly=True, samesite="lax")
    return Connecte(login=user.login, nom=user.nom, role=Role(user.role), jeton=token)


@router.post("/deconnexion")
def deconnexion(response: Response, _u: CurrentUser = Depends(publique)) -> dict[str, str]:
    response.delete_cookie(COOKIE_NAME)
    return {"statut": "déconnecté"}


@router.get("/moi")
def moi(user: CurrentUser = Depends(lecteur_mdp_provisoire)) -> Moi:
    return Moi(
        login=user.login,
        nom=user.nom,
        role=user.role,
        authentifie=user.authentifie,
        mdp_a_changer=user.mdp_a_changer,
    )


class ChangementMdp(BaseModel):
    actuel: str
    nouveau: str


@router.post("/moi/mot-de-passe")
def changer_mot_de_passe(
    body: ChangementMdp,
    session: Session = Depends(get_session),
    user: CurrentUser = Depends(lecteur_mdp_provisoire),
) -> dict[str, str]:
    from diagbase.comptes import CompteError, change_password

    if not user.compte_connu:
        raise HTTPException(
            403, "Connectez-vous avec un compte DiagBase pour changer de mot de passe."
        )
    try:
        change_password(session, user.login, body.actuel, body.nouveau)
    except CompteError as exc:
        raise HTTPException(400, str(exc)) from exc
    session.commit()
    return {"statut": "mot de passe changé"}
