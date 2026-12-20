"""Données: document types, lists and legal limits of the residential leases (§3.2).

Two types: BAIL_VIDE (unfurnished dwelling) and BAIL_MEUBLE (furnished dwelling). A lease has
no validity period in the sense of a diagnostic: its end (effective date + term) is computed
when it is filed. Its main value is the rent excluding charges, in euros per month.

The legal limits below are a simplified, hand-written reading used by the quality checks: a
gap is reported (the lease goes to review), never corrected.
"""

from __future__ import annotations

from diagbase.domaines.baux.schemas import ExtractionBailMeuble, ExtractionBailVide
from diagbase.domaines.contrat import DocumentType, ListSpec
from diagbase.referentiel import Archetype

BAIL_VIDE = "BAIL_VIDE"
BAIL_MEUBLE = "BAIL_MEUBLE"

CHAMP_DATE = "date_effet"
UNITE = "€/mois"

REQUIRED: tuple[str, ...] = (
    "bailleur.nom",
    "bailleur.identifiant",
    "locataires",
    "logement.adresse",
    "date_effet",
    "duree",
    "loyer_hc",
)

TYPES_DOCUMENT: tuple[DocumentType, ...] = (
    DocumentType(
        code=BAIL_VIDE,
        libelle="Bail d'habitation (logement vide)",
        libelle_court="Bail vide",
        archetype=Archetype.VALEUR,
        schema=ExtractionBailVide,
        champs_obligatoires=REQUIRED,
        champ_date=CHAMP_DATE,
        unite_canonique=UNITE,
    ),
    DocumentType(
        code=BAIL_MEUBLE,
        libelle="Bail d'habitation (logement meublé)",
        libelle_court="Bail meublé",
        archetype=Archetype.VALEUR,
        schema=ExtractionBailMeuble,
        champs_obligatoires=REQUIRED,
        champ_date=CHAMP_DATE,
        unite_canonique=UNITE,
    ),
)

# The tenants of a lease, paired by name. They carry no verdict.
LISTS: dict[str, ListSpec] = {"locataires": ListSpec(key="nom", verdict=None)}

# No scalar verdict with a vocabulary: a lease states terms, not conclusions.
VERDICTS: tuple[str, ...] = ()

# Security deposit cap, in months of rent excluding charges.
DEPOT_MAX_MOIS: dict[str, int] = {BAIL_VIDE: 1, BAIL_MEUBLE: 2}
# Minimum term, in months (3 years unfurnished, 1 year furnished; no special case).
DUREE_MIN_MOIS: dict[str, int] = {BAIL_VIDE: 36, BAIL_MEUBLE: 12}
# Plausible rent excluding charges per m² and per month (euros).
LOYER_M2_MIN = 3.0
LOYER_M2_MAX = 60.0
