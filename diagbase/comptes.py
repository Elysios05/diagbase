"""User accounts: creation, activation, roles, passwords (administration + self-service).

Rules: the last active administrator can never be demoted nor deactivated; passwords have
at least 10 characters; an account created or reset by an administrator must change its
password at first login; every change is journaled (never the password itself).
"""

from __future__ import annotations

import re

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from diagbase import models as m
from diagbase.pipeline.states import journal
from diagbase.security import hash_password, verify_password

LOGIN_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{1,39}$")
MIN_PASSWORD = 10


class CompteError(ValueError):
    pass


def _get(session: Session, login: str) -> m.Utilisateur:
    user = session.scalar(select(m.Utilisateur).where(m.Utilisateur.login == login))
    if user is None:
        raise CompteError(f"utilisateur inconnu : {login}")
    return user


def _check_password(password: str) -> None:
    if len(password) < MIN_PASSWORD:
        raise CompteError(f"le mot de passe doit faire au moins {MIN_PASSWORD} caractères")
    if password.isdigit() or password.isalpha():
        raise CompteError("le mot de passe doit mêler lettres et chiffres ou symboles")


def _active_admins(session: Session) -> int:
    return int(
        session.scalar(
            select(func.count())
            .select_from(m.Utilisateur)
            .where(m.Utilisateur.role == m.Role.ADMIN.value, m.Utilisateur.actif.is_(True))
        )
        or 0
    )


def _protect_last_admin(session: Session, user: m.Utilisateur) -> None:
    if user.role == m.Role.ADMIN and user.actif and _active_admins(session) <= 1:
        raise CompteError("impossible de retirer le dernier administrateur actif")


def create_user(
    session: Session, login: str, nom: str, role: m.Role, mot_de_passe: str, acteur: str
) -> m.Utilisateur:
    login = login.strip().lower()
    if not LOGIN_RE.match(login):
        raise CompteError("identifiant invalide (2 à 40 caractères : lettres, chiffres, . _ -)")
    if session.scalar(select(m.Utilisateur.id).where(m.Utilisateur.login == login)):
        raise CompteError(f"l'identifiant « {login} » existe déjà")
    if not nom.strip():
        raise CompteError("le nom est obligatoire")
    _check_password(mot_de_passe)
    user = m.Utilisateur(
        login=login,
        nom=nom.strip(),
        role=m.Role(role).value,
        mot_de_passe_hash=hash_password(mot_de_passe),
        mdp_a_changer=True,
    )
    session.add(user)
    journal(session, None, "droits", acteur, f"compte {login} créé (rôle {user.role})")
    session.flush()
    return user


def set_role(session: Session, login: str, role: m.Role, acteur: str) -> None:
    user = _get(session, login)
    if role != m.Role.ADMIN:
        _protect_last_admin(session, user)
    avant = user.role
    user.role = m.Role(role).value
    journal(session, None, "droits", acteur, f"{login} : {avant} → {user.role}")
    session.flush()


def set_active(session: Session, login: str, actif: bool, acteur: str) -> None:
    user = _get(session, login)
    if not actif:
        _protect_last_admin(session, user)
    user.actif = actif
    journal(
        session, None, "droits", acteur, f"compte {login} {'réactivé' if actif else 'désactivé'}"
    )
    session.flush()


def reset_password(session: Session, login: str, nouveau: str, acteur: str) -> None:
    """Administrator reset: the user must change it at next login."""
    user = _get(session, login)
    _check_password(nouveau)
    user.mot_de_passe_hash = hash_password(nouveau)
    user.mdp_a_changer = True
    journal(session, None, "droits", acteur, f"mot de passe de {login} réinitialisé")
    session.flush()


def change_password(session: Session, login: str, actuel: str, nouveau: str) -> None:
    """Self-service change: requires the current password."""
    user = _get(session, login)
    if not verify_password(actuel, user.mot_de_passe_hash):
        raise CompteError("mot de passe actuel incorrect")
    if actuel == nouveau:
        raise CompteError("le nouveau mot de passe doit être différent de l'actuel")
    _check_password(nouveau)
    user.mot_de_passe_hash = hash_password(nouveau)
    user.mdp_a_changer = False
    journal(session, None, "droits", login, "mot de passe changé")
    session.flush()
