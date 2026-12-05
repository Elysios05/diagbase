"""Unit recognition and conversion to canonical units.

Numbers are stored with their original value and unit (``mesures.valeur_origine`` /
``unite_origine``) and converted to the canonical unit of the type for querying.
"""

from __future__ import annotations

import re

from diagbase.normalisation import strip_accents

# kind -> (canonical unit, {normalised unit key: factor to canonical})
UNITS: dict[str, tuple[str, dict[str, float]]] = {
    "energie_surfacique": (
        "kWh/m²/an",
        {"kwh/m2/an": 1.0, "wh/m2/an": 0.001, "mwh/m2/an": 1000.0},
    ),
    "ges_surfacique": (
        "kgCO2/m²/an",
        {"kgco2/m2/an": 1.0, "kg/m2/an": 1.0, "gco2/m2/an": 0.001, "tco2/m2/an": 1000.0},
    ),
    "plomb_surfacique": (
        "mg/cm²",
        {"mg/cm2": 1.0, "ug/cm2": 0.001, "g/m2": 0.1, "mg/m2": 0.0001},
    ),
    "surface": ("m²", {"m2": 1.0, "cm2": 0.0001}),
}


class UnknownUnit(ValueError):
    pass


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
    canonical, table = UNITS[kind]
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
