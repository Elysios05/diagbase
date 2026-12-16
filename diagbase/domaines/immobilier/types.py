"""Données: document types, lists and scalar verdicts of the real estate domain.

Phase 1 (P1-1): built from the existing catalogue (:mod:`diagbase.referentiel`) and the
lists of the mock reader, without moving them. P1-2 moves the definitions here.
"""

from __future__ import annotations

from diagbase.domaines.contrat import DocumentType, ListSpec
from diagbase.domaines.immobilier.schemas import SCHEMAS
from diagbase.extraction.heuristique import VERDICT_LISTS, VERDICT_SCALARS
from diagbase.referentiel import TYPES

# Short labels of badges and filters; same text as TYPE_LABELS in web/src/labels.ts (a test
# checks it) until the interface reads them from the API (phase 3).
LIBELLES_COURTS: dict[str, str] = {
    "DPE": "DPE",
    "AMIANTE": "Amiante",
    "PLOMB": "Plomb",
    "ELECTRICITE": "Électricité",
    "GAZ": "Gaz",
    "TERMITES": "Termites",
    "ERP": "ERP",
    "CARREZ": "Carrez",
}

TYPES_DOCUMENT: tuple[DocumentType, ...] = tuple(
    DocumentType(
        code=code.value,
        libelle=definition.libelle,
        libelle_court=LIBELLES_COURTS[code.value],
        archetype=definition.archetype,
        schema=SCHEMAS[code.value],
        champs_obligatoires=definition.champs_obligatoires,
        champ_date="date_visite",
        unite_canonique=definition.unite_canonique,
        validite=definition.validite,
    )
    for code, definition in TYPES.items()
)

# list name -> pairing key and verdict field of a row.
LISTS: dict[str, ListSpec] = {
    name: ListSpec(key=key, verdict=verdict) for name, key, verdict in VERDICT_LISTS
}

# Verdicts emptied when unreadable on a scan. The audit of wrong verdicts
# (extraction/verdicts.py) also watches zone_sismicite and potentiel_radon: P1-3b decides
# whether those two levels are verdicts of the domain.
VERDICTS: tuple[str, ...] = VERDICT_SCALARS
