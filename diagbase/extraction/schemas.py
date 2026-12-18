"""Structured-output schemas, one per diagnostic type (SPEC §3).

The generic bricks (``Strict``, ``vocabulary``, ``Nombre``, ``DateFr``, ``Mesure``, tolerant
JSON) live in :mod:`diagbase.extraction.champs` and are re-exported here. The schema of a
type is found through the domain registry (:func:`parse_extraction`, :func:`json_schema_for`).

The real estate models below should live in ``diagbase/domaines/immobilier/schemas.py``; they
stay here for now because loading that module runs the registry, which imports
``pipeline.versement``, which imports these models at load time: an import cycle (#140).
``diagbase.domaines.immobilier.schemas`` re-exports them.

This module is imported by the registry (through ``pipeline.versement``): it reads the
registry only inside functions, never when it is loaded.
"""

from __future__ import annotations

from typing import Annotated, Any, Literal, cast

from pydantic import AfterValidator, Field, ValidationError

from diagbase.extraction.champs import (  # noqa: F401  (re-exported until P1-10)
    _FENCE_RE,
    _INVISIBLE,
    _QUOTES,
    _TRAILING_COMMA_RE,
    AUTRE_RE,
    DateFr,
    Mesure,
    Nombre,
    Strict,
    StructureError,
    _date,
    _number,
    loads_tolerant,
    vocabulary,
)
from diagbase.referentiel import TypeDiagnostic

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

SCHEMAS: dict[TypeDiagnostic, type[ExtractionBase]] = {
    TypeDiagnostic.DPE: ExtractionDPE,
    TypeDiagnostic.AMIANTE: ExtractionAmiante,
    TypeDiagnostic.PLOMB: ExtractionPlomb,
    TypeDiagnostic.ELECTRICITE: ExtractionElectricite,
    TypeDiagnostic.GAZ: ExtractionGaz,
    TypeDiagnostic.TERMITES: ExtractionTermites,
    TypeDiagnostic.ERP: ExtractionERP,
    TypeDiagnostic.CARREZ: ExtractionCarrez,
}


def parse_extraction(payload: dict[str, Any]) -> ExtractionBase:
    """Validate a raw extraction dict against the schema of its declared type."""
    from diagbase.domaines import all_types

    if not isinstance(payload, dict):
        raise StructureError("la sortie n'est pas un objet JSON")
    code = payload.get("type_diagnostic")
    document_type = all_types().get(str(code))
    if document_type is None:
        raise StructureError(f"type_diagnostic inconnu : {code!r}")
    try:
        validated = document_type.schema.model_validate(payload)
    except ValidationError as exc:
        raise StructureError(str(exc)) from exc
    # Phase 1: every registered type is a real estate model; phase 2 widens the return type.
    return cast(ExtractionBase, validated)


def json_schema_for(code: str) -> dict[str, Any]:
    """JSON schema of the AI answer for the document type ``code``."""
    from diagbase.domaines import all_types

    return all_types()[code].schema.model_json_schema()
