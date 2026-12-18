"""Extraction: AI output models of the real estate types (SPEC §3).

Moved as is from :mod:`diagbase.extraction.schemas` (P1-10). ``SCHEMAS`` maps each type code
to its model; the registry reads it through ``types.TYPES_DOCUMENT``. This module only imports
the generic schema bricks of :mod:`diagbase.extraction.champs` (leaf module).
"""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import AfterValidator, Field

from diagbase.extraction.champs import DateFr, Mesure, Strict, vocabulary

PRESENCE = ("PRESENCE", "ABSENCE")
RESULTATS_POINT = ("CONFORME", "ANOMALIE", "NON_VERIFIABLE")
TYPES_BIEN = ("APPARTEMENT", "MAISON", "LOCAL", "IMMEUBLE")
CLASSES_DPE = ("A", "B", "C", "D", "E", "F", "G")

Presence = Annotated[str | None, AfterValidator(vocabulary(*PRESENCE))]
ResultatPoint = Annotated[str | None, AfterValidator(vocabulary(*RESULTATS_POINT))]
TypeBien = Annotated[str | None, AfterValidator(vocabulary(*TYPES_BIEN))]
ClasseDPE = Annotated[str | None, AfterValidator(vocabulary(*CLASSES_DPE))]


class Bien(Strict):
    adresse: str | None = None
    code_postal: str | None = None
    ville: str | None = None
    type_bien: TypeBien = None
    annee_construction: int | None = None
    surface: Mesure | None = None
    lot: str | None = None
    reference_cadastrale: str | None = None


class Diagnostiqueur(Strict):
    raison_sociale: str | None = None
    nom_operateur: str | None = None
    numero_certification: str | None = None
    organisme_certificateur: str | None = None


class PointControle(Strict):
    code: str | None = None
    libelle: str | None = None
    resultat: ResultatPoint = None
    commentaire: str | None = None
    localisation: str | None = None


class MateriauAmiante(Strict):
    materiau: str | None = None
    localisation: str | None = None
    resultat: Presence = None


class ResultatDPE(Strict):
    classe_energie: ClasseDPE = None
    classe_ges: ClasseDPE = None
    consommation_energie: Mesure | None = None
    emissions_ges: Mesure | None = None


class ResultatAmiante(Strict):
    presence_amiante: Presence = None
    materiaux: list[MateriauAmiante] = Field(default_factory=list)


class ResultatPlomb(Strict):
    concentration_max: Mesure | None = None
    nombre_unites_diagnostiquees: int | None = None
    presence_plomb: Presence = None


class ResultatComposite(Strict):
    points_controle: list[PointControle] = Field(default_factory=list)


class ResultatTermites(Strict):
    presence_termites: Presence = None


class Risque(Strict):
    code: str | None = None
    libelle: str | None = None
    exposition: Presence = None


class ResultatERP(Strict):
    risques: list[Risque] = Field(default_factory=list)
    zone_sismicite: int | None = Field(default=None, ge=1, le=5)
    potentiel_radon: int | None = Field(default=None, ge=1, le=3)


class ResultatCarrez(Strict):
    surface_carrez: Mesure | None = None
    surface_hors_carrez: Mesure | None = None


class ExtractionBase(Strict):
    bien: Bien = Field(default_factory=Bien)
    diagnostiqueur: Diagnostiqueur = Field(default_factory=Diagnostiqueur)
    date_visite: DateFr = None
    date_rapport: DateFr = None
    synthese: str | None = None
    niveau_confiance: float = Field(ge=0, le=1)
    extrait_justificatif: str
    alertes: list[str] = Field(default_factory=list)


class ExtractionDPE(ExtractionBase):
    type_diagnostic: Literal["DPE"] = "DPE"
    resultat: ResultatDPE = Field(default_factory=ResultatDPE)


class ExtractionAmiante(ExtractionBase):
    type_diagnostic: Literal["AMIANTE"] = "AMIANTE"
    resultat: ResultatAmiante = Field(default_factory=ResultatAmiante)


class ExtractionPlomb(ExtractionBase):
    type_diagnostic: Literal["PLOMB"] = "PLOMB"
    resultat: ResultatPlomb = Field(default_factory=ResultatPlomb)


class ExtractionElectricite(ExtractionBase):
    type_diagnostic: Literal["ELECTRICITE"] = "ELECTRICITE"
    resultat: ResultatComposite = Field(default_factory=ResultatComposite)


class ExtractionGaz(ExtractionBase):
    type_diagnostic: Literal["GAZ"] = "GAZ"
    resultat: ResultatComposite = Field(default_factory=ResultatComposite)


class ExtractionTermites(ExtractionBase):
    type_diagnostic: Literal["TERMITES"] = "TERMITES"
    resultat: ResultatTermites = Field(default_factory=ResultatTermites)


class ExtractionERP(ExtractionBase):
    type_diagnostic: Literal["ERP"] = "ERP"
    resultat: ResultatERP = Field(default_factory=ResultatERP)


class ExtractionCarrez(ExtractionBase):
    type_diagnostic: Literal["CARREZ"] = "CARREZ"
    resultat: ResultatCarrez = Field(default_factory=ResultatCarrez)


Extraction = (
    ExtractionDPE
    | ExtractionAmiante
    | ExtractionPlomb
    | ExtractionElectricite
    | ExtractionGaz
    | ExtractionTermites
    | ExtractionERP
    | ExtractionCarrez
)

SCHEMAS: dict[str, type[ExtractionBase]] = {
    "DPE": ExtractionDPE,
    "AMIANTE": ExtractionAmiante,
    "PLOMB": ExtractionPlomb,
    "ELECTRICITE": ExtractionElectricite,
    "GAZ": ExtractionGaz,
    "TERMITES": ExtractionTermites,
    "ERP": ExtractionERP,
    "CARREZ": ExtractionCarrez,
}
