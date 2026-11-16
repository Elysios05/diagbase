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

from pydantic import AfterValidator, BaseModel, BeforeValidator, ConfigDict, Field, ValidationError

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


def _number(value: Any) -> Any:
    """Accept '12,5', '1 250,0', '12.5' as written in French documents."""
    if isinstance(value, str):
        cleaned = value.replace("\u202f", "").replace("\u00a0", "").replace(" ", "")
        cleaned = cleaned.replace(",", ".")
        if re.fullmatch(r"[+-]?\d+(\.\d+)?", cleaned):
            return float(cleaned)
    return value


def _date(value: Any) -> Any:
    """Accept ISO and day-first dates (12/03/2024, 12.03.2024); impossible dates fail."""
    if isinstance(value, str):
        m = re.fullmatch(r"(\d{1,2})[/.-](\d{1,2})[/.-](\d{4})", value.strip())
        if m:
            day, month, year = (int(x) for x in m.groups())
            return date(year, month, day)  # ValueError on 31/02 -> validation error
    return value


Nombre = Annotated[float | None, BeforeValidator(_number)]
DateFr = Annotated[date | None, BeforeValidator(_date)]


class Mesure(Strict):
    """A number exactly as written in the document, with its original unit."""

    valeur: Nombre = None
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


class StructureError(ValueError):
    """The AI output cannot be used (not JSON, or does not match the schema)."""


_FENCE_RE = re.compile(r"^```(?:json)?\s*|\s*```$", re.IGNORECASE)
_TRAILING_COMMA_RE = re.compile(r",\s*([}\]])")
_INVISIBLE = dict.fromkeys(map(ord, "\u200b\u200c\u200d\ufeff\u00a0"), " ")
_QUOTES = {ord("“"): '"', ord("”"): '"', ord("„"): '"'}


def loads_tolerant(raw: str) -> Any:
    """Parse an AI answer that should be JSON but may be wrapped in prose or code fences,
    use typographic quotes, invisible characters or trailing commas. A truncated answer
    (no closing brace) is still a structure error."""
    import json

    text = raw.strip().translate(_INVISIBLE)
    text = _FENCE_RE.sub("", text).strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end <= start:
        raise StructureError("aucun objet JSON complet dans la réponse (réponse tronquée ?)")
    candidate = _TRAILING_COMMA_RE.sub(r"\1", text[start : end + 1].translate(_QUOTES))
    try:
        return json.loads(candidate)
    except json.JSONDecodeError as exc:
        raise StructureError(f"JSON invalide : {exc}") from exc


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
