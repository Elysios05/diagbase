"""Données: document types, lists and VAT rates of the supplier invoices (docs/domaines.md §3.2).

Two types: FACTURE (an invoice: lines and totals) and AVOIR (a credit note: negative amounts
and the number of the invoice it cancels). An invoice has no validity period. Its main value
is the total including VAT, in euros.
"""

from __future__ import annotations

from diagbase.domaines.contrat import DocumentType, ListSpec
from diagbase.domaines.factures.schemas import ExtractionAvoir, ExtractionFacture
from diagbase.referentiel import Archetype

FACTURE = "FACTURE"
AVOIR = "AVOIR"

CHAMP_DATE = "date_facture"
UNITE = "€"

REQUIRED: tuple[str, ...] = (
    "fournisseur.raison_sociale",
    "fournisseur.identifiant",
    "numero",
    "date_facture",
    "total_ht",
    "total_tva",
    "total_ttc",
)

TYPES_DOCUMENT: tuple[DocumentType, ...] = (
    DocumentType(
        code=FACTURE,
        libelle="Facture fournisseur",
        libelle_court="Facture",
        archetype=Archetype.VALEUR,
        schema=ExtractionFacture,
        champs_obligatoires=REQUIRED,
        champ_date=CHAMP_DATE,
        unite_canonique=UNITE,
    ),
    DocumentType(
        code=AVOIR,
        libelle="Avoir fournisseur",
        libelle_court="Avoir",
        archetype=Archetype.VALEUR,
        schema=ExtractionAvoir,
        champs_obligatoires=(*REQUIRED, "facture_origine"),
        champ_date=CHAMP_DATE,
        unite_canonique=UNITE,
    ),
)

# The lines of an invoice, paired by their printed code (« L01 »). They carry no verdict.
LISTS: dict[str, ListSpec] = {"lignes": ListSpec(key="code", verdict=None)}

# No scalar verdict with a vocabulary: an invoice states amounts, not conclusions.
VERDICTS: tuple[str, ...] = ()

# VAT rates (percent) an invoice may use; any other rate is reported by the quality checks.
TAUX_TVA: tuple[float, ...] = (20.0, 10.0, 5.5, 2.1, 0.0)
