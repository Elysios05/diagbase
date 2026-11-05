"""Aliases learnt from human review: a variant spelling mapped to a canonical value.

Aliases are applied symmetrically: to the AI value when a report is parsed, and to the
reference value when comparing (so an alias can also fix a misspelt reference entry).
"""

from __future__ import annotations

import copy
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from diagbase.models import Alias
from diagbase.normalisation import normalize_key

ALIAS_FIELDS: tuple[str, ...] = (
    "diagnostiqueur.raison_sociale",
    "diagnostiqueur.organisme_certificateur",
    "diagnostiqueur.numero_certification",
    "bien.ville",
    "bien.adresse",
    "bien.reference_cadastrale",
    "bien.lot",
)


def get_path(payload: dict[str, Any], path: str) -> Any:
    cur: Any = payload
    for part in path.split("."):
        if not isinstance(cur, dict):
            return None
        cur = cur.get(part)
    return cur


def set_path(payload: dict[str, Any], path: str, value: Any) -> None:
    parts = path.split(".")
    cur = payload
    for part in parts[:-1]:
        nxt = cur.get(part)
        if not isinstance(nxt, dict):
            nxt = {}
            cur[part] = nxt
        cur = nxt
    cur[parts[-1]] = value


class AliasIndex:
    """In-memory lookup of aliases for one evaluation run."""

    def __init__(self, session: Session) -> None:
        self.session = session
        self._by_key: dict[tuple[str, str], Alias] = {
            (a.champ, a.cle_variante): a for a in session.scalars(select(Alias)).all()
        }

    def canonical(self, champ: str, value: Any, count: bool = False) -> Any:
        if not isinstance(value, str) or not value:
            return value
        alias = self._by_key.get((champ, normalize_key(value)))
        if alias is None:
            return value
        if count:
            alias.nb_utilisations += 1
        return alias.valeur_canonique


def apply_aliases(
    session: Session, payload: dict[str, Any], index: AliasIndex | None = None
) -> tuple[dict[str, Any], list[dict[str, str]]]:
    """Return a copy of ``payload`` with aliased fields replaced by their canonical value."""
    index = index or AliasIndex(session)
    out = copy.deepcopy(payload)
    applied: list[dict[str, str]] = []
    for champ in ALIAS_FIELDS:
        value = get_path(out, champ)
        canon = index.canonical(champ, value, count=True)
        if canon != value:
            set_path(out, champ, canon)
            applied.append({"champ": champ, "variante": str(value), "canonique": str(canon)})
    return out, applied


def upsert_alias(session: Session, champ: str, variante: str, canonique: str, auteur: str) -> Alias:
    if champ not in ALIAS_FIELDS:
        raise ValueError(f"le champ {champ!r} n'accepte pas d'alias")
    key = normalize_key(variante)
    if not key or key == normalize_key(canonique):
        raise ValueError("la variante et la valeur canonique sont identiques")
    alias = session.scalar(select(Alias).where(Alias.champ == champ, Alias.cle_variante == key))
    if alias is None:
        alias = Alias(champ=champ, valeur_variante=variante, cle_variante=key, cree_par=auteur)
        session.add(alias)
    alias.valeur_canonique = canonique
    session.flush()
    return alias
