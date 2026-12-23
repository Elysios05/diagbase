"""The two readings of a critical field, for the review and detail screens (issue #225).

With the double reading on (#217), a critical field whose two readings differ is left empty
and an alert carries both. This module turns these alerts into structured data, so the
screens never parse a French sentence. The alert itself is read by ``quality.verdicts``.
Nothing here chooses between the two readings.
"""

from __future__ import annotations

import re
from typing import Any

from pydantic import BaseModel

from diagbase import models as m
from diagbase.api.pages import Zone, positions_de
from diagbase.domaines import domain_of_type
from diagbase.extraction.double_lecture import (
    NON_LUE,
    POSITION_PREMIERE,
    POSITION_SECONDE,
    critical_fields,
    critical_values,
)
from diagbase.quality.domaine import QualitySpec
from diagbase.quality.verdicts import lire_alertes, verdicts_bloquants
from diagbase.unites import unit_key

# Alerts written before #236 have six significant digits: from this amount on, they may be
# rounded (12 345,67 € was written « 12345.7 € »). The exact ones always carry two decimals.
MONTANT_ARRONDI = 10_000
_DEUX_DECIMALES = re.compile(r"^-?\d+\.\d{2,}$")

_MESURE = re.compile(r"^(?P<nombre>-?\d+(?:\.\d+)?(?:e[+-]?\d+)?) ?(?P<unite>.*)$")


class Lecture(BaseModel):
    """One of the two readings of a field."""

    valeur: str | None  # as shown to the reviewer; None = nothing was read
    # What « Reprendre » puts in the input box; None = to be typed by hand (nothing read, a
    # field that cannot be typed, or a value the alert may have rounded).
    a_reprendre: str | None
    zones: list[Zone]  # where it is written; empty = not found (see EcranRevue.positions)


class ChampDeuxLectures(BaseModel):
    """A field whose two readings differ."""

    champ: str  # technical path, e.g. "resultat.defaillances[D07].gravite" for a list row
    libelle: str
    premiere: Lecture
    seconde: Lecture
    a_trancher: bool  # still empty, and not accepted as empty by a forced validation
    valeur_retenue: Any  # the value in the report now; None = still empty
    # The reviewer may type a value for it: always False on the detail, and for a list row that
    # the extraction does not have, or has twice (#237).
    modifiable: bool
    unite_saisie: str | None  # unit of a typed value ("mois"); None = no unit


def _unite_saisie(champ: str, spec: QualitySpec) -> str | None:
    """Unit given by the domain to a number typed by hand in ``champ``."""
    entry = spec.manual_entries.get(champ)
    typed = entry("0") if entry else None
    return str(typed["unite"]) if isinstance(typed, dict) else None


def _a_reprendre(valeur: str, unite: str | None, spec: QualitySpec) -> str | None:
    """Text to type so that ``valeur`` is saved exactly, or None if that is not certain.

    A typed measure is a bare number in ``unite``: « 3 ans » becomes « 36 » (months). Only a
    whole number is converted, by a whole factor: never a rounded result."""
    if unite is None:
        return valeur
    mo = _MESURE.match(valeur)
    if mo is None:
        return None
    nombre = float(mo["nombre"])
    if abs(nombre) >= MONTANT_ARRONDI and not _DEUX_DECIMALES.match(mo["nombre"]):
        return None
    facteurs = next((f for canonique, f in spec.units.values() if canonique == unite), {})
    facteur = facteurs.get(unit_key(mo["unite"]))
    if facteur == 1:
        return mo["nombre"].replace(".", ",")
    if facteur and facteur > 1 and facteur.is_integer() and nombre.is_integer():
        return str(int(nombre * facteur))
    return None


def _lecture(brute: str | None, unite: str | None, spec: QualitySpec, modifiable: bool) -> Lecture:
    """One reading, from its text in the alert (its zones are added by the caller)."""
    if not brute or brute == NON_LUE:
        return Lecture(valeur=None, a_reprendre=None, zones=[])
    return Lecture(
        valeur=brute.replace(".", ",") if unite else brute,  # a measure: French decimal comma
        a_reprendre=_a_reprendre(brute, unite, spec) if modifiable else None,
        zones=[],
    )


def lectures_de(r: m.Rapport, modifiables: set[str] | None = None) -> list[ChampDeuxLectures]:
    """Fields of ``r`` whose two readings differ, in the order of the alerts; empty for a
    report without double reading. ``modifiables``: fields the review lets a person type."""
    payload = r.json_extrait or {}
    desaccords = [v for v in lire_alertes(payload.get("alertes")) if v.desaccord]
    if not desaccords:
        return []
    code = str(payload.get("type_diagnostic"))
    try:
        spec = domain_of_type(code).quality
        valeurs = critical_values(payload, critical_fields(code))
    except KeyError:  # a type no domain declares any more
        return []
    a_trancher = {v.champ for v in verdicts_bloquants(payload, r.neutralisations)}
    positions = positions_de(r) or {}

    out: list[ChampDeuxLectures] = []
    for v in desaccords:
        modifiable = v.champ in (modifiables or set())
        unite = _unite_saisie(v.champ, spec)
        premiere = _lecture(v.lu, unite, spec, modifiable)
        seconde = _lecture(v.seconde, unite, spec, modifiable)
        premiere.zones = positions.get(v.champ + POSITION_PREMIERE, [])
        seconde.zones = positions.get(v.champ + POSITION_SECONDE, [])
        out.append(
            ChampDeuxLectures(
                champ=v.champ,
                libelle=v.libelle[:1].upper() + v.libelle[1:],
                premiere=premiere,
                seconde=seconde,
                a_trancher=v.champ in a_trancher,
                valeur_retenue=valeurs.get(v.champ),
                modifiable=modifiable,
                unite_saisie=unite,
            )
        )
    return out
