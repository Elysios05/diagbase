"""Detection of the document type from its text; the type routes prompt + schema.

The patterns come from the domains (``ExtractionSpec.rules``): phrases are matched from the
most specific to the most general, after removing the excluded phrases (a DPE mentions « gaz
à effet de serre », which is not a gas report). The core functions work on type codes
(``str``); ``detect_type``, ``type_scores`` and ``title_types`` still give the real estate
enumeration (phase 1: the pipeline and its tests compare members; codes everywhere in phase 2).

The domain registry is read at each call (a few dozen patterns), never when this module is
loaded.
"""

from __future__ import annotations

import re
from typing import TYPE_CHECKING

from diagbase.extraction.domaine import DetectionRule
from diagbase.normalisation import strip_accents

if TYPE_CHECKING:
    from diagbase.domaines.immobilier.types import TypeDiagnostic

MIN_SCORE = 4
# A rule this heavy is a report title (« Diagnostic de performance énergétique »), not a mention.
TITLE_WEIGHT = 10


def _rules() -> tuple[DetectionRule, ...]:
    """Patterns of every domain, in registry order (ties go to the first type matched)."""
    from diagbase.domaines import DOMAINES

    return tuple(rule for d in DOMAINES.values() for rule in d.extraction.rules)


def _excluded() -> tuple[str, ...]:
    from diagbase.domaines import DOMAINES

    return tuple(pattern for d in DOMAINES.values() for pattern in d.extraction.excluded)


def _fold(texte: str) -> str:
    folded = strip_accents(texte).lower()
    for pattern in _excluded():
        folded = re.sub(pattern, " ", folded)
    return folded


def code_scores(texte: str) -> dict[str, int]:
    """Score of each type code found in ``texte`` (types without any match are absent)."""
    folded = _fold(texte)
    scores: dict[str, int] = {}
    for rule in _rules():
        hits = len(re.findall(rule.pattern, folded))
        if hits:
            scores[rule.type_code] = scores.get(rule.type_code, 0) + rule.weight * min(hits, 3)
    return scores


def title_codes(texte: str) -> set[str]:
    """Type codes whose title (a rule of weight >= ``TITLE_WEIGHT``) appears in ``texte``."""
    folded = _fold(texte)
    return {
        rule.type_code
        for rule in _rules()
        if rule.weight >= TITLE_WEIGHT and re.search(rule.pattern, folded)
    }


def detect_code(texte: str) -> str | None:
    """Code of the type with the best score, if it reaches ``MIN_SCORE``."""
    scores = code_scores(texte)
    if not scores:
        return None
    best, score = max(scores.items(), key=lambda kv: kv[1])
    return best if score >= MIN_SCORE else None


# Real estate enumeration (phase 1), imported inside the functions: the domain package loads
# the registry, which this module must not do when it is loaded.


def type_scores(texte: str) -> dict[TypeDiagnostic, int]:
    """Score of each type found in ``texte`` (types without any match are absent)."""
    from diagbase.domaines.immobilier.types import TypeDiagnostic

    return {TypeDiagnostic(code): score for code, score in code_scores(texte).items()}


def title_types(texte: str) -> set[TypeDiagnostic]:
    """Types whose report title (a rule of weight >= ``TITLE_WEIGHT``) appears in ``texte``."""
    from diagbase.domaines.immobilier.types import TypeDiagnostic

    return {TypeDiagnostic(code) for code in title_codes(texte)}


def detect_type(texte: str) -> TypeDiagnostic | None:
    from diagbase.domaines.immobilier.types import TypeDiagnostic

    code = detect_code(texte)
    return None if code is None else TypeDiagnostic(code)
