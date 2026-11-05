"""Structured-output schemas, one per diagnostic type (SPEC §3).

Absolute rules encoded here:
- every field is nullable: ``null`` when absent from the document;
- numbers are copied verbatim together with their *original* unit (``Mesure``);
- controlled vocabularies, anything else must be written ``AUTRE: <texte>``;
- ``niveau_confiance`` and ``extrait_justificatif`` are mandatory, plus an ``alertes`` list.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from datetime import date
from typing import Annotated, Any, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, ValidationError

from diagbase.referentiel import TypeDiagnostic

AUTRE_RE = re.compile(r"^AUTRE: .+", re.DOTALL)


def vocabulary(*allowed: str) -> Callable[[str | None], str | None]:
    """Validator restricting a value to ``allowed`` or ``AUTRE: …``."""

    def check(value: str | None) -> str | None:
        if value is None or value in allowed or AUTRE_RE.match(value):
            return value
        raise ValueError(f"valeur hors vocabulaire {allowed!r} (utiliser 'AUTRE: …'): {value!r}")

    return check


PRESENCE = ("PRESENCE", "ABSENCE")
RESULTATS_POINT = ("CONFORME", "ANOMALIE", "NON_VERIFIABLE")
TYPES_BIEN = ("APPARTEMENT", "MAISON", "LOCAL", "IMMEUBLE")
CLASSES_DPE = ("A", "B", "C", "D", "E", "F", "G")

Presence = Annotated[str | None, AfterValidator(vocabulary(*PRESENCE))]
ResultatPoint = Annotated[str | None, AfterValidator(vocabulary(*RESULTATS_POINT))]
TypeBien = Annotated[str | None, AfterValidator(vocabulary(*TYPES_BIEN))]
ClasseDPE = Annotated[str | None, AfterValidator(vocabulary(*CLASSES_DPE))]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Mesure(Strict):
    """A number exactly as written in the document, with its original unit."""

    valeur: float | None = None
    unite: str | None = None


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


class ExtractionBase(Strict):
    bien: Bien = Field(default_factory=Bien)
    diagnostiqueur: Diagnostiqueur = Field(default_factory=Diagnostiqueur)
    date_visite: date | None = None
    date_rapport: date | None = None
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


Extraction = (
    ExtractionDPE
    | ExtractionAmiante
    | ExtractionPlomb
    | ExtractionElectricite
    | ExtractionGaz
    | ExtractionTermites
)

SCHEMAS: dict[TypeDiagnostic, type[ExtractionBase]] = {
    TypeDiagnostic.DPE: ExtractionDPE,
    TypeDiagnostic.AMIANTE: ExtractionAmiante,
    TypeDiagnostic.PLOMB: ExtractionPlomb,
    TypeDiagnostic.ELECTRICITE: ExtractionElectricite,
    TypeDiagnostic.GAZ: ExtractionGaz,
    TypeDiagnostic.TERMITES: ExtractionTermites,
}


class StructureError(ValueError):
    """The AI output cannot be used (not JSON, or does not match the schema)."""


def parse_extraction(payload: dict[str, Any]) -> ExtractionBase:
    """Validate a raw extraction dict against the schema of its declared type."""
    if not isinstance(payload, dict):
        raise StructureError("la sortie n'est pas un objet JSON")
    code = payload.get("type_diagnostic")
    try:
        schema = SCHEMAS[TypeDiagnostic(str(code))]
    except (ValueError, KeyError) as exc:
        raise StructureError(f"type_diagnostic inconnu : {code!r}") from exc
    try:
        return schema.model_validate(payload)
    except ValidationError as exc:
        raise StructureError(str(exc)) from exc


def json_schema_for(code: TypeDiagnostic) -> dict[str, Any]:
    return SCHEMAS[code].model_json_schema()
