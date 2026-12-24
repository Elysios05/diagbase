"""Roles, checked server-side (SPEC §8).

Every endpoint must declare its role with :func:`require_role` or :func:`public`; a test walks
all routes and fails when one does not. An unknown account is a *Lecteur*.

An account whose password is still provisional (``mdp_a_changer``) is refused on every non-public
route except the few declared with ``allow_provisional=True`` (who am I, change my password); logout
is public.

With ``DIAGBASE_ACCES_ANONYME=false``, a caller without an active DiagBase account is refused
(401) on the same routes: he only reaches the login screen.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from fastapi import Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from diagbase.config import get_settings
from diagbase.db import get_session
from diagbase.models import Role, Utilisateur
from diagbase.security import cle_session, read_token, version_mdp

COOKIE_NAME = "diagbase_session"
ROLE_MARKER = "__diagbase_role__"
RANK = {Role.LECTEUR: 1, Role.RELECTEUR: 2, Role.ADMIN: 3}
PROVISIONAL_MARKER = "__diagbase_allow_provisional__"
MDP_PROVISOIRE = (
    "Votre mot de passe est provisoire : changez-le dans « Mon compte » avant de continuer."
)


@dataclass(frozen=True)
class CurrentUser:
    login: str
    nom: str
    role: Role
    authentifie: bool = False
    mdp_a_changer: bool = False
    compte_connu: bool = False

    def has(self, role: Role) -> bool:
        return RANK[self.role] >= RANK[role]


ANONYMOUS = CurrentUser(login="anonyme", nom="Visiteur", role=Role.LECTEUR)


def _identity(request: Request) -> tuple[str, str | None] | None:
    """(login, password print of the session); the print is None for a trusted proxy header."""
    settings = get_settings()
    token = request.cookies.get(COOKIE_NAME)
    auth = request.headers.get("authorization", "")
    if auth.lower().startswith("bearer "):
        token = auth[7:].strip()
    if token:
        body = read_token(token, cle_session(settings.secret_key, settings.data_dir))
        if body and isinstance(body.get("sub"), str):
            return str(body["sub"]), str(body.get("v", ""))
    if settings.auth_trust_header:
        header = request.headers.get("x-utilisateur")
        if header:
            return header.strip(), None
    return None


def current_user(request: Request, session: Session = Depends(get_session)) -> CurrentUser:
    identity = _identity(request)
    if not identity:
        return ANONYMOUS
    login, version = identity
    user = session.scalar(select(Utilisateur).where(Utilisateur.login == login))
    if user is None or not user.actif:
        # Unknown account = Lecteur.
        return CurrentUser(login=login, nom=login, role=Role.LECTEUR, authentifie=True)
    if version is not None and version != version_mdp(user.mot_de_passe_hash):
        return ANONYMOUS  # the password changed since this session was opened
    return CurrentUser(
        login=user.login,
        nom=user.nom,
        role=Role(user.role),
        authentifie=True,
        mdp_a_changer=user.mdp_a_changer,
        compte_connu=True,
    )


def connexion_requise(user: CurrentUser) -> bool:
    """True when anonymous access is closed and ``user`` has no active DiagBase account."""
    return not get_settings().acces_anonyme and not user.compte_connu


def require_role(role: Role, *, allow_provisional: bool = False) -> Callable[..., CurrentUser]:
    """Dependency enforcing a minimal role; marks the endpoint for the role-coverage test.

    A provisional password blocks the route unless ``allow_provisional`` is set.
    """

    def dependency(user: CurrentUser = Depends(current_user)) -> CurrentUser:
        if connexion_requise(user) and not allow_provisional:
            raise HTTPException(status_code=401, detail="Connectez-vous pour utiliser DiagBase.")
        if user.mdp_a_changer and not allow_provisional:
            raise HTTPException(status_code=403, detail=MDP_PROVISOIRE)
        if not user.has(role):
            raise HTTPException(
                status_code=403,
                detail=(
                    f"Action réservée au rôle « {role.value} » (votre rôle : {user.role.value})."
                ),
            )
        return user

    setattr(dependency, ROLE_MARKER, role)
    setattr(dependency, PROVISIONAL_MARKER, allow_provisional)
    dependency.__name__ = f"require_{role.value}"
    return dependency


def public() -> Callable[..., CurrentUser]:
    """Explicitly public endpoint (health check, login page, static files)."""

    def dependency(user: CurrentUser = Depends(current_user)) -> CurrentUser:
        return user

    setattr(dependency, ROLE_MARKER, "public")
    return dependency


lecteur = require_role(Role.LECTEUR)
relecteur = require_role(Role.RELECTEUR)
admin = require_role(Role.ADMIN)
# Only for "who am I" and "change my password": usable with a provisional password.
lecteur_mdp_provisoire = require_role(Role.LECTEUR, allow_provisional=True)
publique = public()


def declared_role(dependant: Any) -> str | None:
    """Walk a FastAPI dependant tree and return the declared role marker, if any."""
    stack = [dependant]
    while stack:
        dep = stack.pop()
        call = getattr(dep, "call", None)
        marker = getattr(call, ROLE_MARKER, None)
        if marker is not None:
            return str(marker)
        stack.extend(getattr(dep, "dependencies", []))
    return None


def allows_provisional(dependant: Any) -> bool:
    """True when the route's role dependency accepts a provisional password (or is public)."""
    stack = [dependant]
    while stack:
        dep = stack.pop()
        call = getattr(dep, "call", None)
        marker = getattr(call, ROLE_MARKER, None)
        if marker is not None:
            return marker == "public" or bool(getattr(call, PROVISIONAL_MARKER, False))
        stack.extend(getattr(dep, "dependencies", []))
    return False


def iter_api_routes(routes: list[Any]) -> list[Any]:
    """Flatten an app's routes (FastAPI may wrap included routers)."""
    from fastapi.routing import APIRoute

    out: list[Any] = []
    for route in routes:
        if isinstance(route, APIRoute):
            out.append(route)
        original = getattr(route, "original_router", None)
        if original is not None:
            out.extend(iter_api_routes(list(original.routes)))
    return out
