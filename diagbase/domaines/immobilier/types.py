"""Données: document types, lists and scalar verdicts of the real estate domain.

The lists, scalar verdicts, short labels and anchoring date are defined here. The type
definitions themselves (enumeration, ``TYPES``, thresholds) are still read from
:mod:`diagbase.referentiel`: moving them here makes an import cycle as long as the domain
modules wrap the core services (see issue #139); they move once the wrappers are gone.
"""

from __future__ import annotations

from diagbase.domaines.contrat import DocumentType, ListSpec
from diagbase.domaines.immobilier.schemas import SCHEMAS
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

# Every real estate diagnostic is anchored on the date of the visit.
CHAMP_DATE = "date_visite"

TYPES_DOCUMENT: tuple[DocumentType, ...] = tuple(
    DocumentType(
        code=code.value,
        libelle=definition.libelle,
        libelle_court=LIBELLES_COURTS[code.value],
        archetype=definition.archetype,
        schema=SCHEMAS[code.value],
        champs_obligatoires=definition.champs_obligatoires,
        champ_date=CHAMP_DATE,
        unite_canonique=definition.unite_canonique,
        validite=definition.validite,
    )
    for code, definition in TYPES.items()
)

# list name -> pairing key and verdict field of a row. Same values as VERDICT_LISTS of the
# mock reader (extraction/heuristique.py, a test checks it) until it reads them here (P1-3b).
LISTS: dict[str, ListSpec] = {
    "points_controle": ListSpec(key="code", verdict="resultat"),
    "materiaux": ListSpec(key="materiau", verdict="resultat"),
    "risques": ListSpec(key="code", verdict="exposition"),
}

# Verdicts emptied when unreadable on a scan; same values as VERDICT_SCALARS of the mock
# reader (a test checks it). The audit of wrong verdicts (extraction/verdicts.py) also
# watches zone_sismicite and potentiel_radon: P1-3b decides whether those two levels are
# verdicts of the domain.
VERDICTS: tuple[str, ...] = (
    "classe_energie",
    "classe_ges",
    "presence_amiante",
    "presence_plomb",
    "presence_termites",
)
