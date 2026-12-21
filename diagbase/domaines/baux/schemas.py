"""Extraction: AI output models of the residential leases (docs/domaines.md §3.2).

Both types share one shape: the landlord, the tenants, the dwelling, the dates, the term and
the money (rent excluding charges, charges and how they are paid, security deposit), each
amount copied with the unit it is written in (« €/mois », « €/an », « 3 ans », « 36 mois »).
Nothing is ever converted or computed here: the monthly rent and the end of the lease are
computed when the lease is filed, and a deposit above the legal cap is copied as written (the
quality checks report it).

Only imports the generic schema bricks (:mod:`diagbase.extraction.champs`, a leaf module).
"""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import AfterValidator, Field

from diagbase.extraction.champs import CommonExtraction, DateFr, Mesure, Nombre, Strict, vocabulary

MODALITES: tuple[str, ...] = ("PROVISION", "FORFAIT")


class Bailleur(Strict):
    nom: str | None = None  # as printed (« SCI des Tilleuls », « S.C.I. LES TILLEULS »)
    identifiant: str | None = None  # company number as printed (fictitious, invalid)
    adresse: str | None = None


class Locataire(Strict):
    nom: str | None = None


class Logement(Strict):
    adresse: str | None = None
    code_postal: str | None = None
    ville: str | None = None
    type: str | None = None  # as printed: « Appartement », « Maison », « Studio »
    surface: Mesure | None = None  # living area, « 48,5 m² »
    nb_pieces: Nombre = None
    lot: str | None = None  # co-ownership lot number, as printed


class ExtractionBailBase(CommonExtraction):
    """Fields of every residential lease (BAIL_VIDE, BAIL_MEUBLE)."""

    bailleur: Bailleur = Field(default_factory=Bailleur)
    locataires: list[Locataire] = Field(default_factory=list)
    logement: Logement = Field(default_factory=Logement)
    date_signature: DateFr = None
    date_effet: DateFr = None
    duree: Mesure | None = None  # « 3 ans », « 36 mois »
    loyer_hc: Mesure | None = None  # rent excluding charges, « 650 €/mois », « 7 800 €/an »
    charges: Mesure | None = None
    modalite_charges: Annotated[str | None, AfterValidator(vocabulary(*MODALITES))] = None
    depot_garantie: Mesure | None = None
    indice_reference: str | None = None  # rent review index, as printed


class ExtractionBailVide(ExtractionBailBase):
    type_diagnostic: Literal["BAIL_VIDE"] = "BAIL_VIDE"


class ExtractionBailMeuble(ExtractionBailBase):
    type_diagnostic: Literal["BAIL_MEUBLE"] = "BAIL_MEUBLE"


SCHEMAS: dict[str, type[ExtractionBailBase]] = {
    "BAIL_VIDE": ExtractionBailVide,
    "BAIL_MEUBLE": ExtractionBailMeuble,
}
