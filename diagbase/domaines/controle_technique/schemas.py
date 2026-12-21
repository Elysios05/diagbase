"""Extraction: AI output models of the vehicle roadworthiness tests (docs/domaines.md §3.2).

Both types share one shape: the vehicle, the test centre, the dates and the result. The result
holds the **written** verdict and the defects as listed (code, wording, gravity, location);
the verdict is copied as written, never deduced from the defects, and a defect is never deduced
from the verdict. The mileage is copied with the unit it is written in (« km », « mi »).

Only imports the generic schema bricks (:mod:`diagbase.extraction.champs`, a leaf module).
"""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import AfterValidator, Field

from diagbase.extraction.champs import CommonExtraction, DateFr, Mesure, Strict, vocabulary

VerdictEcrit = Annotated[
    str | None,
    AfterValidator(vocabulary("FAVORABLE", "DEFAVORABLE_MAJEURE", "DEFAVORABLE_CRITIQUE")),
]
Gravite = Annotated[str | None, AfterValidator(vocabulary("MINEURE", "MAJEURE", "CRITIQUE"))]


class Vehicule(Strict):
    immatriculation: str | None = None
    vin: str | None = None
    marque: str | None = None
    modele: str | None = None
    categorie: str | None = None
    energie: str | None = None
    date_premiere_immatriculation: DateFr = None
    kilometrage: Mesure | None = None


class Centre(Strict):
    raison_sociale: str | None = None
    numero_agrement: str | None = None
    controleur: str | None = None
    numero_agrement_controleur: str | None = None
    adresse: str | None = None
    ville: str | None = None


class Defaillance(Strict):
    code: str | None = None  # code as printed (« D07 »): pairs a defect across readings
    libelle: str | None = None
    gravite: Gravite = None
    localisation: str | None = None


class ResultatControle(Strict):
    verdict: VerdictEcrit = None
    defaillances: list[Defaillance] = Field(default_factory=list)


class ExtractionControleBase(CommonExtraction):
    """Fields of every roadworthiness test document (CT_PERIODIQUE, CT_CONTRE_VISITE)."""

    vehicule: Vehicule = Field(default_factory=Vehicule)
    centre: Centre = Field(default_factory=Centre)
    date_controle: DateFr = None
    date_limite_contre_visite: DateFr = None
    controle_initial: DateFr = None  # CT_CONTRE_VISITE: date of the initial test
    resultat: ResultatControle = Field(default_factory=ResultatControle)


class ExtractionCTPeriodique(ExtractionControleBase):
    type_diagnostic: Literal["CT_PERIODIQUE"] = "CT_PERIODIQUE"


class ExtractionContreVisite(ExtractionControleBase):
    type_diagnostic: Literal["CT_CONTRE_VISITE"] = "CT_CONTRE_VISITE"


SCHEMAS: dict[str, type[ExtractionControleBase]] = {
    "CT_PERIODIQUE": ExtractionCTPeriodique,
    "CT_CONTRE_VISITE": ExtractionContreVisite,
}
