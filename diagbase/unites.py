"""Unit recognition and conversion to canonical units.

Numbers are stored with their original value and unit (``mesures.valeur_origine`` /
``unite_origine``) and converted to the canonical unit of the type for querying.

The unit tables belong to the domains (``QualitySpec.units``, P1-4b); this module merges them
and refuses two domains that give the same kind different tables. ``UNITS`` (the merged
tables) stays importable from here until P1-10.
"""

from __future__ import annotations

import re
from typing import Any

from diagbase.normalisation import strip_accents


class UnknownUnit(ValueError):
    pass


def all_units() -> dict[str, tuple[str, dict[str, float]]]:
    """Unit tables of every domain, by kind (ValueError if two domains disagree on a kind)."""
    # Read at call time: the domain modules import this module.
    from diagbase.domaines import DOMAINES

    merged: dict[str, tuple[str, dict[str, float]]] = {}
    for domain in DOMAINES.values():
        for kind, table in domain.quality.units.items():
            if kind in merged and merged[kind] != table:
                raise ValueError(f"grandeur « {kind} » déclarée avec deux tables d'unités")
            merged[kind] = table
    return merged


def __getattr__(name: str) -> Any:
    # ``UNITS`` moved to the domains (P1-4b); old imports keep working until P1-10.
    if name == "UNITS":
        return all_units()
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


def unit_key(unit: str) -> str:
    """Normalise a unit as written: 'kWhEP/m².an' -> 'kwh/m2/an'."""
    u = strip_accents(unit.replace("µ", "u").replace("μ", "u")).lower()
    u = u.replace("²", "2").replace("₂", "2")
    u = re.sub(r"\s+", "", u)
    u = u.replace("kwhep", "kwh").replace("kwhef", "kwh").replace("whep", "wh")
    u = re.sub(r"(kg|g|t)(eq|e)?co2(eq|e)?", r"\1co2", u)
    u = u.replace("m2.an", "m2/an").replace("m2an", "m2/an").replace("m2/annee", "m2/an")
    u = u.replace(".an", "/an")
    u = re.sub(r"/an(nee)?$", "/an", u)
    u = re.sub(r"/a$", "/an", u)
    u = u.replace("m.2", "m2").replace("m.", "m")
    return u


def to_canonical(value: float, unit: str | None, kind: str) -> tuple[float, str]:
    canonical, table = all_units()[kind]
    if unit is None or not unit.strip():
        raise UnknownUnit(f"unité absente pour {kind}")
    factor = table.get(unit_key(unit))
    if factor is None:
        raise UnknownUnit(f"unité inconnue « {unit} » pour {kind} (attendu : {canonical})")
    return round(value * factor, 6), canonical


def is_known(unit: str | None, kind: str) -> bool:
    try:
        to_canonical(1.0, unit, kind)
    except UnknownUnit:
        return False
    return True
