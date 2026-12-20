"""Extraction: AI output models of the supplier invoices (docs/domaines.md §3.2).

Both types share one shape: a supplier, a client, the invoice header, the lines and the three
totals, each amount copied with the unit it is written in (« € », « EUR », « k€ »). An AVOIR
(credit note) writes its amounts negative and names the invoice it cancels
(``facture_origine``). Nothing is ever recomputed here: a total that does not match its lines
is copied as written, and the quality checks report the gap.

Only imports the generic schema bricks (:mod:`diagbase.extraction.champs`, a leaf module).
"""

from __future__ import annotations

from typing import Literal

from pydantic import Field

from diagbase.extraction.champs import CommonExtraction, DateFr, Mesure, Nombre, Strict


class Fournisseur(Strict):
    raison_sociale: str | None = None
    identifiant: str | None = None  # company number as printed (fictitious, invalid)
    tva_intracom: str | None = None
    adresse: str | None = None
    code_postal: str | None = None
    ville: str | None = None


class Client(Strict):
    raison_sociale: str | None = None
    adresse: str | None = None


class LigneFacture(Strict):
    code: str | None = None  # line code as printed (« L01 »): pairs a line across readings
    designation: str | None = None
    quantite: Nombre = None
    prix_unitaire: Mesure | None = None
    taux_tva: Nombre = None  # percent as printed: 20, 5.5
    montant_ht: Mesure | None = None


class ExtractionFactureBase(CommonExtraction):
    """Fields of every supplier invoice document (FACTURE, AVOIR)."""

    fournisseur: Fournisseur = Field(default_factory=Fournisseur)
    client: Client = Field(default_factory=Client)
    numero: str | None = None
    date_facture: DateFr = None
    date_echeance: DateFr = None
    devise: str | None = None
    facture_origine: str | None = None  # AVOIR: number of the invoice it cancels
    lignes: list[LigneFacture] = Field(default_factory=list)
    total_ht: Mesure | None = None
    total_tva: Mesure | None = None
    total_ttc: Mesure | None = None


class ExtractionFacture(ExtractionFactureBase):
    type_diagnostic: Literal["FACTURE"] = "FACTURE"


class ExtractionAvoir(ExtractionFactureBase):
    type_diagnostic: Literal["AVOIR"] = "AVOIR"


SCHEMAS: dict[str, type[ExtractionFactureBase]] = {
    "FACTURE": ExtractionFacture,
    "AVOIR": ExtractionAvoir,
}
