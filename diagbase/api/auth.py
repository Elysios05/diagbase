"""Login / logout (demo accounts; see bootstrap.DEMO_USERS)."""

from __future__ import annotations

from functools import lru_cache

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from diagbase.auth import (
    COOKIE_NAME,
    CurrentUser,
    connexion_requise,
    lecteur_mdp_provisoire,
    publique,
)
from diagbase.config import get_settings
from diagbase.db import get_session
from diagbase.limiteur import connexions
from diagbase.models import Role, Utilisateur
from diagbase.security import (
    cle_session,
    hash_ancien,
    hash_password,
    sign_token,
    verify_password,
    version_mdp,
)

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
    connexion_requise: bool  # anonymous access is closed: only the login screen is usable


@lru_cache(maxsize=1)
def _hash_leurre() -> str:
    """Checked for an unknown login, so that the answer takes as long as for a known one."""
    return hash_password("leurre")


def ouvrir_session(request: Request, response: Response, user: Utilisateur) -> str:
    """Set the session cookie of ``user`` and return its token."""
    settings = get_settings()
    token = sign_token(
        {"sub": user.login, "v": version_mdp(user.mot_de_passe_hash)},
        cle_session(settings.secret_key, settings.data_dir),
    )
    response.set_cookie(
        COOKIE_NAME,
        token,
        httponly=True,
        samesite="lax",
        secure=request.url.scheme == "https",
    )
    return token


@router.post("/connexion")
def connexion(
    body: Identifiants,
    request: Request,
    response: Response,
    session: Session = Depends(get_session),
    _u: CurrentUser = Depends(publique),
) -> Connecte:
    cle = (request.client.host if request.client else "", body.login)
    attente = connexions.attente(cle)
    if attente:
        raise HTTPException(
            429,
            f"Trop d'essais : réessayez dans {attente} secondes.",
            headers={"Retry-After": str(attente)},
        )
    user = session.scalar(select(Utilisateur).where(Utilisateur.login == body.login))
    correct = verify_password(body.mot_de_passe, user.mot_de_passe_hash if user else _hash_leurre())
    if user is None or not user.actif or not correct:
        connexions.echec(cle)
        raise HTTPException(401, "Identifiant ou mot de passe incorrect.")
    connexions.succes(cle)
    if hash_ancien(user.mot_de_passe_hash):
        user.mot_de_passe_hash = hash_password(body.mot_de_passe)
        session.commit()
    token = ouvrir_session(request, response, user)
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
        connexion_requise=connexion_requise(user),
    )


class ChangementMdp(BaseModel):
    actuel: str
    nouveau: str


@router.post("/moi/mot-de-passe")
def changer_mot_de_passe(
    body: ChangementMdp,
    request: Request,
    response: Response,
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
    compte = session.scalars(select(Utilisateur).where(Utilisateur.login == user.login)).one()
    ouvrir_session(request, response, compte)  # the other sessions of the account end here
    return {"statut": "mot de passe changé"}
