"""Extraction: prompt wording, detection rules, mock reader and reading labels.

Phase 1 (P1-1): taken from the existing modules without moving them. The prompt must stay
byte-identical (empreintes), so ``INTRO`` and ``VERDICT_EXAMPLES`` are read from it, not the
other way round; P1-3a inverts this.
"""

from __future__ import annotations

from typing import Any

from diagbase.extraction import detection, heuristique, localisation
from diagbase.extraction.domaine import DetectionRule, ExtractionSpec
from diagbase.extraction.prompts import SYSTEM_PROMPT, TYPE_INSTRUCTIONS
from diagbase.referentiel import TypeDiagnostic

INTRO = SYSTEM_PROMPT.splitlines()[0]
# Examples of verdicts quoted in absolute rule 6 (line break and indent as in the prompt).
VERDICT_EXAMPLES = (
    "présence / absence, exposé / non exposé, classe, résultat d'un point de\n   contrôle"
)


def read_mock(texte: str, type_code: str, ocr: bool) -> dict[str, Any]:
    """The mock reader, called with a type code (``str``) instead of the enumeration."""
    return heuristique.extract(texte, TypeDiagnostic(type_code), ocr=ocr)


EXTRACTION = ExtractionSpec(
    intro=INTRO,
    verdict_examples=VERDICT_EXAMPLES,
    instructions={code.value: text for code, text in TYPE_INSTRUCTIONS.items()},
    rules=tuple(
        DetectionRule(pattern=pattern, type_code=code.value, weight=weight)
        for pattern, code, weight in detection._RULES
    ),
    excluded=tuple(detection._EXCLUDE),
    read_mock=read_mock,
    reading_labels=heuristique.LABELS,
    field_labels=localisation.FIELD_LABELS,
    written_forms=localisation.VOCABULARY,
)
