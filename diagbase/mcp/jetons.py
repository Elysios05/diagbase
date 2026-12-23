"""Personal tokens of the MCP server (issue #216).

An administrator creates a token for an account; the token is shown once and only its SHA-256 is
stored (a token is 32 random bytes: a fast hash is enough, there is nothing to brute-force). At
every call :func:`utilisateur_du_jeton` finds the token, checks that it is neither revoked nor
expired, and reads the role from the account (a role change or a deactivated account applies at
once; an account whose password is still provisional is refused, as in the interface). Error
messages are in French: they are shown to the user of the AI client.
"""

from __future__ import annotations

import hashlib
import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from diagbase import models as m
from diagbase.auth import CurrentUser

PREFIXE_JETON = "dbmcp_"
LONGUEUR_PREFIXE = 12  # characters kept in clear to recognise a token in the list
JOURS_DEFAUT = 180
JOURS_MAX = 3650


class JetonError(ValueError):
    """Refused token operation (French message)."""


class JetonInvalide(PermissionError):
    """Missing, unknown, revoked or expired token, or inactive account (French message)."""


@dataclass(frozen=True)
class JetonInfo:
    """A token as listed for an administrator (never the token itself)."""

    id: int
    login: str
    libelle: str
    prefixe: str
    cree_le: str
    cree_par: str
    expire_le: str | None
    revoque_le: str | None
    derniere_utilisation: str | None


def empreinte(jeton: str) -> str:
    """SHA-256 (hex) of a token, the only form stored."""
    return hashlib.sha256(jeton.encode("utf-8")).hexdigest()


def _admin(session: Session, login: str) -> m.Utilisateur:
    user = session.scalar(select(m.Utilisateur).where(m.Utilisateur.login == login))
    if user is None or not user.actif or user.role != m.Role.ADMIN:
        raise JetonError(f"« {login} » n'est pas un compte administrateur actif.")
    return user


def _iso(value: datetime | None) -> str | None:
    return None if value is None else value.isoformat(timespec="seconds")


def _info(j: m.JetonMcp) -> JetonInfo:
    return JetonInfo(
        id=j.id,
        login=j.utilisateur.login,
        libelle=j.libelle,
        prefixe=j.prefixe,
        cree_le=j.cree_le.isoformat(timespec="seconds"),
        cree_par=j.cree_par,
        expire_le=_iso(j.expire_le),
        revoque_le=_iso(j.revoque_le),
        derniere_utilisation=_iso(j.derniere_utilisation),
    )


def creer_jeton(
    session: Session, login: str, libelle: str, admin: str, *, jours: int | None = JOURS_DEFAUT
) -> tuple[str, JetonInfo]:
    """Create a token for the account ``login``; returns ``(token, info)``.

    ``admin`` must be an active administrator. ``jours``: validity in days (``None`` = until
    revoked, to be asked for explicitly). The token is returned once, it cannot be read again.
    The caller commits.
    """
    _admin(session, admin)
    user = session.scalar(select(m.Utilisateur).where(m.Utilisateur.login == login))
    if user is None:
        raise JetonError(f"Compte inconnu : « {login} ».")
    if not user.actif:
        raise JetonError(f"Le compte « {login} » est désactivé.")
    libelle = (libelle or "").strip()
    if not libelle:
        raise JetonError("Donnez un libellé au jeton (ex. « Claude Desktop, poste de Marie »).")
    if jours is not None and not 1 <= jours <= JOURS_MAX:
        raise JetonError(f"La durée doit être comprise entre 1 et {JOURS_MAX} jours.")
    jeton = PREFIXE_JETON + secrets.token_urlsafe(32)
    now = m.utcnow()
    row = m.JetonMcp(
        utilisateur=user,
        libelle=libelle[:120],
        empreinte=empreinte(jeton),
        prefixe=jeton[:LONGUEUR_PREFIXE],
        cree_le=now,
        cree_par=admin,
        expire_le=None if jours is None else now + timedelta(days=jours),
    )
    session.add(row)
    session.flush()
    return jeton, _info(row)


def lister_jetons(session: Session, login: str | None = None) -> list[JetonInfo]:
    """Every token (of ``login`` if given), the most recent first."""
    q = select(m.JetonMcp).order_by(m.JetonMcp.id.desc())
    if login:
        q = q.join(m.JetonMcp.utilisateur).where(m.Utilisateur.login == login)
    return [_info(j) for j in session.scalars(q).all()]


def revoquer_jeton(session: Session, jeton_id: int, admin: str) -> JetonInfo:
    """Revoke a token at once (it is kept in the list, marked revoked). The caller commits."""
    _admin(session, admin)
    row = session.get(m.JetonMcp, jeton_id)
    if row is None:
        raise JetonError(f"Jeton n° {jeton_id} introuvable.")
    if row.revoque_le is None:
        row.revoque_le = m.utcnow()
        row.revoque_par = admin
        session.flush()
    return _info(row)


def utilisateur_du_jeton(session: Session, jeton: str | None) -> CurrentUser:
    """The account behind ``jeton``, with its role read now; :class:`JetonInvalide` otherwise.

    Stamps ``derniere_utilisation`` (the caller commits)."""
    jeton = (jeton or "").strip()
    if not jeton:
        raise JetonInvalide(
            "Jeton manquant : demandez un jeton personnel à un administrateur de DiagBase."
        )
    row = session.scalar(select(m.JetonMcp).where(m.JetonMcp.empreinte == empreinte(jeton)))
    if row is None:
        raise JetonInvalide("Jeton inconnu.")
    now = m.utcnow()
    if row.revoque_le is not None:
        raise JetonInvalide("Ce jeton a été révoqué.")
    if row.expire_le is not None and row.expire_le <= now:
        raise JetonInvalide("Ce jeton a expiré : demandez-en un nouveau à un administrateur.")
    user = row.utilisateur
    if not user.actif:
        raise JetonInvalide(f"Le compte « {user.login} » est désactivé.")
    if user.mdp_a_changer:
        raise JetonInvalide(
            f"Le mot de passe du compte « {user.login} » est provisoire : "
            "changez-le dans DiagBase pour utiliser ce jeton."
        )
    row.derniere_utilisation = now
    return CurrentUser(
        login=user.login,
        nom=user.nom,
        role=m.Role(user.role),
        authentifie=True,
        compte_connu=True,
    )
