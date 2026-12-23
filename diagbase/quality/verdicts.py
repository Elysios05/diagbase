"""Unreadable verdicts on scans (issue #15, Alexandre's decision of 6 Dec).

When OCR cannot read a verdict cleanly (energy class, presence, exposure, result of a control
point…), the extraction leaves it empty and raises the alert
``verdict illisible : <field path> (lu « … »)``. Such a report must never be committed
automatically: the quality engine turns each of these alerts into a blocking error, so the report
always goes to human review.

The alert prefix is a plain shared string (the quality engine does not import the extraction
heuristics); a test checks it stays equal to ``extraction.heuristique.UNREADABLE_VERDICT``.

The double reading of the critical fields (issue #217) raises, for a field whose two readings
differ, the alert ``lectures en désaccord : <field path> (1re lecture « … », 2de lecture « … »)``
and leaves the field empty: it blocks the same way, with both readings in the blocking error.

A verdict stops blocking when a reviewer has filled it in (the field is no longer empty) or has
accepted the report as is with a reasoned forced validation (the field is then listed in the
report's neutralisations, see ``review.service.force_validate``).
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any

from diagbase.quality.aliases import get_path
from diagbase.quality.libelles import (
    LIBELLE_LECTURES_DESACCORD,
    LIBELLE_VERDICT_ILLISIBLE,
    libelle_champ,
)

ALERTE_PREFIX = "verdict illisible : "
# Same string as ``extraction.double_lecture.ALERTE_DESACCORD`` (tested).
ALERTE_DESACCORD = "lectures en désaccord : "

# Item key of each result list whose items carry a verdict (same keys as the extraction).
CLES_LISTES = {
    "points_controle": "code",
    "materiaux": "materiau",
    "risques": "code",
    "defaillances": "code",  # vehicle roadworthiness tests (#194)
}

_ALERTE = re.compile(r"^verdict illisible : (?P<champ>.+?)(?: \(lu « (?P<lu>.*) »\))?$")
_DESACCORD = re.compile(
    r"^lectures en désaccord : (?P<champ>.+?) "
    r"\(1re lecture « (?P<premiere>.*) », 2de lecture « (?P<seconde>.*) »\)$"
)
_ITEM = re.compile(r"^resultat\.(?P<liste>\w+)\[(?P<cle>[^\]]*)\]\.(?P<verdict>\w+)$")


@dataclass(frozen=True)
class VerdictIllisible:
    champ: str  # technical path, e.g. ``resultat.points_controle[E01].resultat``
    lu: str | None  # what the OCR read, if the alert says it; the 1st reading (desaccord)
    # Double reading (#217): the second reading, when the two readings of the field differ.
    seconde: str | None = None
    desaccord: bool = False

    @property
    def libelle(self) -> str:
        return libelle_champ(self.champ)

    @property
    def famille(self) -> str:
        """Field without the item key (``resultat.points_controle``), to group causes."""
        mo = _ITEM.match(self.champ)
        return f"resultat.{mo['liste']}" if mo else self.champ

    @property
    def motif(self) -> str:
        """Cause of a group of the review queue (``review.service.triage``)."""
        if self.desaccord:
            return f"deux lectures en désaccord : {libelle_champ(self.famille)}"
        return f"verdict illisible sur le scan : {libelle_champ(self.famille)}"

    @property
    def erreur_bloquante(self) -> str:
        if self.desaccord:
            return LIBELLE_LECTURES_DESACCORD.format(
                champ=self.libelle, premiere=self.lu, seconde=self.seconde
            )
        texte = LIBELLE_VERDICT_ILLISIBLE.format(champ=self.libelle)
        return f"{texte} (lu « {self.lu} »)" if self.lu else texte


def lire_alertes(alertes: list[str] | None) -> list[VerdictIllisible]:
    """Unreadable verdicts and fields whose two readings differ (#217), announced by the
    extraction alerts (other alerts are ignored)."""
    found: list[VerdictIllisible] = []
    for alerte in alertes or []:
        texte = str(alerte).strip()
        d = _DESACCORD.match(texte)
        mo = _ALERTE.match(texte)
        if d and d["champ"].strip():
            v = VerdictIllisible(d["champ"].strip(), d["premiere"], d["seconde"], desaccord=True)
        elif mo and mo["champ"].strip():
            v = VerdictIllisible(mo["champ"].strip(), mo["lu"])
        else:
            continue
        if v not in found:
            found.append(v)
    return found


def _valeur(payload: dict[str, Any], champ: str) -> Any:
    mo = _ITEM.match(champ)
    if mo is None:
        return get_path(payload, champ)
    cle = CLES_LISTES.get(mo["liste"])
    items = get_path(payload, f"resultat.{mo['liste']}")
    if cle is None or not isinstance(items, list):
        return None
    item = next(
        (i for i in items if isinstance(i, dict) and str(i.get(cle)) == mo["cle"]),
        None,
    )
    return None if item is None else item.get(mo["verdict"])


def est_vide(payload: dict[str, Any], champ: str) -> bool:
    """True if the verdict is still empty. A path that cannot be found counts as empty
    (fail closed: never let a report through because its path changed)."""
    return _valeur(payload, champ) in (None, "")


def verdicts_bloquants(
    payload: dict[str, Any], neutralisations: Iterable[str] | None = None
) -> list[VerdictIllisible]:
    """Unreadable verdicts that still block: still empty and not accepted by a reviewer."""
    acceptes = set(neutralisations or [])
    return [
        v
        for v in lire_alertes(payload.get("alertes"))
        if v.champ not in acceptes and est_vide(payload, v.champ)
    ]
