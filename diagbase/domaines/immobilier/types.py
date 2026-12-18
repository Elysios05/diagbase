"""Données: document types, lists and scalar verdicts of the real estate domain (SPEC §2).

Each type declares its archetype, the fields that must be present, its validity rule and the
canonical unit of its main value; the detected type routes extraction (prompt + schema).
The definitions moved here as is from :mod:`diagbase.referentiel` (P1-10), which keeps the
generic building blocks (``Archetype``, ``ValidityRule``, ``add_months``).
"""

from __future__ import annotations

import enum
from dataclasses import dataclass, field

from diagbase.domaines.contrat import DocumentType, ListSpec
from diagbase.domaines.immobilier.schemas import SCHEMAS
from diagbase.referentiel import Archetype, ValidityRule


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


# Short labels of badges and filters; same text as TYPE_LABELS in web/src/labels.ts (a test
# checks it) until the interface reads them from the API (phase 3).
LIBELLES_COURTS: dict[str, str] = {
    "DPE": "DPE",
    "AMIANTE": "Amiante",
    "PLOMB": "Plomb",
    "ELECTRICITE": "Électricité",
    "GAZ": "Gaz",
    "TERMITES": "Termites",
    "ERP": "ERP",
    "CARREZ": "Carrez",
}

# Every real estate diagnostic is anchored on the date of the visit.
CHAMP_DATE = "date_visite"

TYPES_DOCUMENT: tuple[DocumentType, ...] = tuple(
    DocumentType(
        code=code.value,
        libelle=definition.libelle,
        libelle_court=LIBELLES_COURTS[code.value],
        archetype=definition.archetype,
        schema=SCHEMAS[code.value],
        champs_obligatoires=definition.champs_obligatoires,
        champ_date=CHAMP_DATE,
        unite_canonique=definition.unite_canonique,
        validite=definition.validite,
    )
    for code, definition in TYPES.items()
)

# list name -> pairing key and verdict field of a row; read by the mock reader, localisation,
# the audit of verdicts and the benchmark.
LISTS: dict[str, ListSpec] = {
    "points_controle": ListSpec(key="code", verdict="resultat"),
    "materiaux": ListSpec(key="materiau", verdict="resultat"),
    "risques": ListSpec(key="code", verdict="exposition"),
}

# Scalar verdicts with a vocabulary, emptied when unreadable on a scan. The audit of wrong
# verdicts also watches the levels zone_sismicite and potentiel_radon
# (``ExtractionSpec.audited_levels``).
VERDICTS: tuple[str, ...] = (
    "classe_energie",
    "classe_ges",
    "presence_amiante",
    "presence_plomb",
    "presence_termites",
)
