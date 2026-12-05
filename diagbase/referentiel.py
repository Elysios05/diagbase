"""Reference catalogue of diagnostic types (SPEC §2).

Each type declares its archetype, the fields that must be present, its validity rule and the
canonical unit of its main value. The detected type routes extraction (prompt + schema).
"""

from __future__ import annotations

import enum
from dataclasses import dataclass, field
from datetime import date


class Archetype(enum.StrEnum):
    BINAIRE = "binaire"
    VALEUR = "valeur"
    COMPOSITE = "composite"


class TypeDiagnostic(enum.StrEnum):
    DPE = "DPE"
    AMIANTE = "AMIANTE"
    PLOMB = "PLOMB"
    ELECTRICITE = "ELECTRICITE"
    GAZ = "GAZ"
    TERMITES = "TERMITES"
    ERP = "ERP"
    CARREZ = "CARREZ"


@dataclass(frozen=True)
class ValidityRule:
    """Validity duration in months. ``None`` = unlimited.

    ``months_if_positive`` applies when the binary/value result is positive (presence of
    asbestos, lead above threshold, anomalies...), ``months`` otherwise.
    """

    months: int | None
    months_if_positive: int | None = None
    description: str = ""

    def is_unlimited(self, positive: bool | None) -> bool:
        """Unlimited validity is granted only when the result is *known* to allow it."""
        if self.months_if_positive is not None:
            return positive is False and self.months is None
        return self.months is None

    def compute(self, date_visite: date | None, positive: bool | None) -> date | None:
        if date_visite is None:
            return None
        if self.months_if_positive is not None and positive is None:
            return None  # result unknown: validity unknown
        months = self.months_if_positive if positive and self.months_if_positive else self.months
        if months is None:
            return None
        return add_months(date_visite, months)


def add_months(d: date, months: int) -> date:
    y, m = divmod(d.month - 1 + months, 12)
    year, month = d.year + y, m + 1
    for day in (d.day, 30, 29, 28):
        try:
            return date(year, month, day)
        except ValueError:
            continue
    raise ValueError(d)  # pragma: no cover


@dataclass(frozen=True)
class TypeDefinition:
    code: TypeDiagnostic
    libelle: str
    archetype: Archetype
    champs_obligatoires: tuple[str, ...]
    validite: ValidityRule
    unite_canonique: str | None = None
    mots_cles: tuple[str, ...] = field(default_factory=tuple)


COMMON_REQUIRED = (
    "bien.adresse",
    "bien.code_postal",
    "bien.ville",
    "diagnostiqueur.raison_sociale",
    "diagnostiqueur.numero_certification",
    "date_visite",
)

TYPES: dict[TypeDiagnostic, TypeDefinition] = {
    TypeDiagnostic.DPE: TypeDefinition(
        code=TypeDiagnostic.DPE,
        libelle="Diagnostic de performance énergétique",
        archetype=Archetype.VALEUR,
        champs_obligatoires=(
            *COMMON_REQUIRED,
            "resultat.classe_energie",
            "resultat.classe_ges",
            "resultat.consommation_energie",
            "resultat.emissions_ges",
        ),
        validite=ValidityRule(months=120, description="10 ans"),
        unite_canonique="kWh/m²/an",
        mots_cles=("performance énergétique", "dpe", "étiquette énergie", "classe énergie"),
    ),
    TypeDiagnostic.AMIANTE: TypeDefinition(
        code=TypeDiagnostic.AMIANTE,
        libelle="Repérage amiante",
        archetype=Archetype.BINAIRE,
        champs_obligatoires=(*COMMON_REQUIRED, "resultat.presence_amiante"),
        validite=ValidityRule(
            months=None, months_if_positive=36, description="illimitée si absence, 3 ans sinon"
        ),
        mots_cles=("amiante", "repérage des matériaux"),
    ),
    TypeDiagnostic.PLOMB: TypeDefinition(
        code=TypeDiagnostic.PLOMB,
        libelle="Constat de risque d'exposition au plomb (CREP)",
        archetype=Archetype.VALEUR,
        champs_obligatoires=(*COMMON_REQUIRED, "resultat.concentration_max"),
        validite=ValidityRule(
            months=None, months_if_positive=12, description="illimitée si < 1 mg/cm², 1 an sinon"
        ),
        unite_canonique="mg/cm²",
        mots_cles=("plomb", "crep", "exposition au plomb"),
    ),
    TypeDiagnostic.ELECTRICITE: TypeDefinition(
        code=TypeDiagnostic.ELECTRICITE,
        libelle="État de l'installation intérieure d'électricité",
        archetype=Archetype.COMPOSITE,
        champs_obligatoires=(*COMMON_REQUIRED, "resultat.points_controle"),
        validite=ValidityRule(months=36, description="3 ans"),
        mots_cles=("électricité", "installation intérieure d'électricité", "electricite"),
    ),
    TypeDiagnostic.GAZ: TypeDefinition(
        code=TypeDiagnostic.GAZ,
        libelle="État de l'installation intérieure de gaz",
        archetype=Archetype.COMPOSITE,
        champs_obligatoires=(*COMMON_REQUIRED, "resultat.points_controle"),
        validite=ValidityRule(months=36, description="3 ans"),
        mots_cles=("gaz", "installation intérieure de gaz"),
    ),
    TypeDiagnostic.TERMITES: TypeDefinition(
        code=TypeDiagnostic.TERMITES,
        libelle="État relatif à la présence de termites",
        archetype=Archetype.BINAIRE,
        champs_obligatoires=(*COMMON_REQUIRED, "resultat.presence_termites"),
        validite=ValidityRule(months=6, description="6 mois"),
        mots_cles=("termites", "insectes xylophages"),
    ),
    TypeDiagnostic.ERP: TypeDefinition(
        code=TypeDiagnostic.ERP,
        libelle="État des risques et pollutions (ERP)",
        archetype=Archetype.COMPOSITE,
        champs_obligatoires=(*COMMON_REQUIRED, "resultat.risques", "resultat.zone_sismicite"),
        validite=ValidityRule(months=6, description="6 mois"),
        mots_cles=("état des risques et pollutions", "erp", "zone de sismicité"),
    ),
    TypeDiagnostic.CARREZ: TypeDefinition(
        code=TypeDiagnostic.CARREZ,
        libelle="Mesurage de la superficie privative (loi Carrez)",
        archetype=Archetype.VALEUR,
        champs_obligatoires=(*COMMON_REQUIRED, "resultat.surface_carrez"),
        validite=ValidityRule(
            months=None, description="illimitée tant que le lot n'est pas modifié"
        ),
        unite_canonique="m²",
        mots_cles=("loi carrez", "superficie privative"),
    ),
}

PLOMB_SEUIL_MG_CM2 = 1.0

# DPE energy class thresholds on primary energy consumption (kWh/m²/year), upper bounds.
DPE_ENERGIE_SEUILS: list[tuple[str, float]] = [
    ("A", 70),
    ("B", 110),
    ("C", 180),
    ("D", 250),
    ("E", 330),
    ("F", 420),
    ("G", float("inf")),
]
# DPE greenhouse-gas class thresholds (kgCO2/m²/year), upper bounds.
DPE_GES_SEUILS: list[tuple[str, float]] = [
    ("A", 6),
    ("B", 11),
    ("C", 30),
    ("D", 50),
    ("E", 70),
    ("F", 100),
    ("G", float("inf")),
]


def classe_from_value(value: float, seuils: list[tuple[str, float]]) -> str:
    for classe, upper in seuils:
        if value <= upper:
            return classe
    return "G"  # pragma: no cover


def get_type(code: str | TypeDiagnostic) -> TypeDefinition:
    return TYPES[TypeDiagnostic(code)]
