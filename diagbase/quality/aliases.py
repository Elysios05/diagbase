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
from diagbase.normalisation import normalize_key, standardise_text


def all_alias_fields() -> tuple[str, ...]:
    """Identity fields of every domain (``QualitySpec.alias_fields``), in declaration order.

    Read from the registry at each call, never when this module is loaded."""
    from diagbase.domaines import DOMAINES

    return tuple(dict.fromkeys(f for d in DOMAINES.values() for f in d.quality.alias_fields))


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
        # Built-in rules first (same word, same value), then what humans taught us.
        value = standardise_text(champ, value)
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
    for champ in all_alias_fields():
        value = get_path(out, champ)
        canon = index.canonical(champ, value, count=True)
        if canon != value:
            set_path(out, champ, canon)
            applied.append({"champ": champ, "variante": str(value), "canonique": str(canon)})
    return out, applied


def upsert_alias(session: Session, champ: str, variante: str, canonique: str, auteur: str) -> Alias:
    if champ not in all_alias_fields():
        raise ValueError(f"le champ {champ!r} n'accepte pas d'alias")
    key = normalize_key(variante)
    if not key or not normalize_key(canonique):
        raise ValueError("un alias exige une variante et une valeur canonique non vides")
    # Transitive resolution: if the canonical value is itself a variant, follow the chain.
    index = AliasIndex(session)
    seen = {key}
    target = canonique
    while True:
        nxt = index.canonical(champ, target)
        if nxt == target:
            break
        if normalize_key(nxt) in seen:
            raise ValueError("cet alias créerait un cycle")
        seen.add(normalize_key(target))
        target = nxt
    canonique = target
    if normalize_key(canonique) == key:
        raise ValueError("la variante et la valeur canonique sont identiques (ou en cycle)")
    alias = session.scalar(select(Alias).where(Alias.champ == champ, Alias.cle_variante == key))
    if alias is None:
        alias = Alias(champ=champ, valeur_variante=variante, cle_variante=key, cree_par=auteur)
        session.add(alias)
    alias.valeur_canonique = canonique
    # Aliases that pointed to the new variant now point to the canonical value.
    for other in session.scalars(select(Alias).where(Alias.champ == champ)).all():
        if other is not alias and normalize_key(other.valeur_canonique) == key:
            other.valeur_canonique = canonique
    session.flush()
    return alias
