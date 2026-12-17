"""Extraction: prompt wording, detection rules, mock reader and reading labels.

Everything the extraction core needs to know about real estate diagnostics: the core
(``extraction/prompts.py``, ``extraction/detection.py``) assembles these pieces and must
produce exactly the same prompt and detection as before the split (empreintes, P1-3a).
"""

from __future__ import annotations

from typing import Any

from diagbase.extraction import heuristique, localisation
from diagbase.extraction.domaine import DetectionRule, ExtractionSpec
from diagbase.referentiel import TypeDiagnostic

# First line of the system prompt.
INTRO = "Tu extrais des données de rapports de diagnostic immobilier français."
# Examples of absolute rule 2 (line break and indent as in the prompt).
DEDUCTION_EXAMPLES = (
    "pas de « ABSENCE » parce\n   qu'aucun matériau n'est listé ; pas de classe calculée à "
    "partir d'une valeur"
)
# Examples of verdicts quoted in absolute rule 6 (line break and indent as in the prompt).
VERDICT_EXAMPLES = (
    "présence / absence, exposé / non exposé, classe, résultat d'un point de\n   contrôle"
)

INSTRUCTIONS: dict[str, str] = {
    "DPE": (
        "Diagnostic de performance énergétique : relève la consommation d'énergie primaire "
        "et les émissions de GES (valeur + unité écrites), la classe énergie et la classe GES "
        "telles qu'imprimées (A à G)."
    ),
    "AMIANTE": (
        "Repérage amiante : presence_amiante = la conclusion écrite (PRESENCE / ABSENCE) ; "
        "liste chaque matériau examiné avec sa localisation et son résultat écrit."
    ),
    "PLOMB": (
        "CREP : concentration maximale (valeur + unité écrites), nombre d'unités de diagnostic, "
        "presence_plomb seulement si le document dit explicitement si le seuil est dépassé."
    ),
    "ELECTRICITE": (
        "Installation électrique : liste TOUS les points de contrôle (code, libellé, résultat "
        "CONFORME / ANOMALIE / NON_VERIFIABLE, localisation, commentaire). Ne calcule aucun "
        "verdict global."
    ),
    "GAZ": (
        "Installation de gaz : liste TOUS les points de contrôle (code, libellé, résultat "
        "CONFORME / ANOMALIE / NON_VERIFIABLE, localisation, commentaire). Ne calcule aucun "
        "verdict global."
    ),
    "TERMITES": ("État termites : presence_termites = la conclusion écrite (PRESENCE / ABSENCE)."),
    "ERP": (
        "État des risques et pollutions : liste chaque risque (code, libellé, exposition "
        "PRESENCE si le bien y est exposé, ABSENCE sinon), la zone de sismicité (1 à 5) et le "
        "potentiel radon (1 à 3) tels qu'écrits."
    ),
    "CARREZ": (
        "Mesurage loi Carrez : surface_carrez = superficie privative (valeur + unité écrites), "
        "surface_hors_carrez = surfaces non prises en compte si elles sont indiquées."
    ),
}

# Detection: (pattern, type, weight), matched from the most specific to the most general.
# Titles weigh more than incidental mentions.
RULES: tuple[DetectionRule, ...] = (
    DetectionRule(r"performance energetique", "DPE", 10),
    DetectionRule(r"\bdpe\b", "DPE", 4),
    DetectionRule(r"etiquette (energie|climat)|classe energie|cl\. en\.", "DPE", 3),
    DetectionRule(r"installation\s+interieure\s+d\W{0,3}electricite", "ELECTRICITE", 10),
    DetectionRule(r"\belec\.", "ELECTRICITE", 4),
    DetectionRule(r"installation\s+interieure\s+de\s+gaz", "GAZ", 10),
    DetectionRule(r"\bgaz\b", "GAZ", 1),
    DetectionRule(r"exposition au plomb|\bcrep\b", "PLOMB", 10),
    DetectionRule(r"\bplomb\b", "PLOMB", 2),
    DetectionRule(r"reperage (des materiaux .{0,40})?amiante|reperage amiante", "AMIANTE", 10),
    DetectionRule(r"amiante", "AMIANTE", 2),
    DetectionRule(r"termites|insectes xylophages", "TERMITES", 10),
    DetectionRule(r"etat des risques et pollutions", "ERP", 12),
    DetectionRule(r"\berp\b|zone de sismicite|potentiel radon", "ERP", 4),
    DetectionRule(r"loi carrez|superficie privative", "CARREZ", 12),
    DetectionRule(r"\bcarrez\b", "CARREZ", 4),
)
# Phrases removed before detection: a DPE mentions « gaz à effet de serre », not a gas report.
EXCLUDED: tuple[str, ...] = (r"gaz a effet de serre", r"emis\. ges", r"emissions ges")

# Numeric levels audited like verdicts (extraction/verdicts.py) but without a vocabulary.
AUDITED_LEVELS: tuple[str, ...] = ("zone_sismicite", "potentiel_radon")


def read_mock(texte: str, type_code: str, ocr: bool) -> dict[str, Any]:
    """The mock reader, called with a type code (``str``) instead of the enumeration."""
    return heuristique.extract(texte, TypeDiagnostic(type_code), ocr=ocr)


EXTRACTION = ExtractionSpec(
    intro=INTRO,
    deduction_examples=DEDUCTION_EXAMPLES,
    verdict_examples=VERDICT_EXAMPLES,
    instructions=INSTRUCTIONS,
    rules=RULES,
    excluded=EXCLUDED,
    read_mock=read_mock,
    reading_labels=heuristique.LABELS,
    field_labels=localisation.FIELD_LABELS,
    written_forms=localisation.VOCABULARY,
    audited_levels=AUDITED_LEVELS,
)
