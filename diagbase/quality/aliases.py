"""Aliases learnt from human review: a variant spelling mapped to a canonical value.

Aliases are applied symmetrically: to the AI value when a report is parsed, and to the
reference value when comparing (so an alias can also fix a misspelt reference entry).
"""

from __future__ import annotations

import copy
import re
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from diagbase.models import Alias
from diagbase.normalisation import normalize_key, standardise_text
from diagbase.quality.libelles import libelle_champ

# Item key of each result list whose items carry a verdict (same keys as the extraction).
CLES_LISTES = {
    "points_controle": "code",
    "materiaux": "materiau",
    "risques": "code",
    "defaillances": "code",  # vehicle roadworthiness tests (#194)
}

# One field of one list row, named by the key of the row: ``resultat.defaillances[D07].gravite``.
_LIGNE = re.compile(r"^(?P<liste>[\w.]+)\[(?P<cle>[^\]]*)\]\.(?P<champ>\w+)$")


class LigneIntrouvable(ValueError):
    """The path names a list row that does not exist, or that exists more than once. The
    message is in French, for the reviewer."""


def all_alias_fields() -> tuple[str, ...]:
    """Identity fields of every domain (``QualitySpec.alias_fields``), in declaration order.

    Read from the registry at each call, never when this module is loaded."""
    from diagbase.domaines import DOMAINES

    return tuple(dict.fromkeys(f for d in DOMAINES.values() for f in d.quality.alias_fields))


def est_chemin_de_ligne(path: str) -> bool:
    return "[" in path


def _lignes(payload: dict[str, Any], path: str) -> tuple[str, list[int], list[Any], str]:
    """``(field, matching indexes, rows, row key)`` of a list row path. No match when the list
    is unknown or missing; a row without a key never matches."""
    mo = _LIGNE.match(path)
    if mo is None:
        return "", [], [], path
    cle = CLES_LISTES.get(mo["liste"].rsplit(".", 1)[-1])
    rows = get_path(payload, mo["liste"])
    if cle is None or not isinstance(rows, list):
        return mo["champ"], [], [], mo["cle"]
    trouvees = [
        i
        for i, row in enumerate(rows)
        if isinstance(row, dict) and row.get(cle) not in (None, "") and str(row[cle]) == mo["cle"]
    ]
    return mo["champ"], trouvees, rows, mo["cle"]


def trouver_ligne(payload: dict[str, Any], path: str) -> tuple[int, dict[str, Any], str]:
    """``(index, row, field)`` of the only row named by ``path`` (``list[key].field``).

    Raises :class:`LigneIntrouvable` when no row, or more than one, has this key: a row is
    never created, and never picked among several (#237)."""
    champ, trouvees, rows, cle = _lignes(payload, path)
    if len(trouvees) == 1:
        return trouvees[0], rows[trouvees[0]], champ
    liste = libelle_champ(path.split("[", 1)[0])
    issue = "relancez l'extraction, forcez la validation ou rejetez le rapport"
    if not trouvees:
        raise LigneIntrouvable(
            f"la ligne « {cle} » n'existe pas dans la liste « {liste} » de l'extraction, et "
            f"DiagBase n'en crée jamais : {issue}"
        )
    raise LigneIntrouvable(
        f"la ligne « {cle} » figure {len(trouvees)} fois dans la liste « {liste} » : impossible "
        f"de savoir laquelle corriger ; {issue}"
    )


def chemin_indexe(payload: dict[str, Any], path: str) -> str:
    """The row path with the rank of the row instead of its key (as in ``Rapport.positions``)."""
    index, _, champ = trouver_ligne(payload, path)
    return f"{path.split('[', 1)[0]}[{index}].{champ}"


def get_path(payload: dict[str, Any], path: str) -> Any:
    """Value at ``path`` (``bien.ville`` or ``resultat.defaillances[D07].gravite``); None when
    the path leads nowhere, or to several rows with the same key."""
    if est_chemin_de_ligne(path):
        champ, trouvees, rows, _ = _lignes(payload, path)
        return rows[trouvees[0]].get(champ) if len(trouvees) == 1 else None
    cur: Any = payload
    for part in path.split("."):
        if not isinstance(cur, dict):
            return None
        cur = cur.get(part)
    return cur


def set_path(payload: dict[str, Any], path: str, value: Any) -> None:
    """Write ``value`` at ``path``. The parent objects are created when missing, but never a
    list row: see :func:`trouver_ligne`."""
    if est_chemin_de_ligne(path):
        _, row, champ = trouver_ligne(payload, path)
        row[champ] = value
        return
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
