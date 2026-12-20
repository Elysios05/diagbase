"""Detection of the document type from its text; the type routes prompt + schema.

The patterns come from the domains (``ExtractionSpec.rules``): phrases are matched from the
most specific to the most general, after removing the excluded phrases (a DPE mentions « gaz
à effet de serre », which is not a gas report). The core functions work on type codes
(``str``); ``detect_type``, ``type_scores`` and ``title_types`` give the real estate
enumeration (:func:`type_member`) for the tests that compare members.

The domain registry is read at each call (a few dozen patterns), never when this module is
loaded. ``domaine`` (a domain code, chosen at deposit) limits the patterns and excluded phrases
to that domain's; ``None`` uses every domain.
"""

from __future__ import annotations

import re
from typing import TYPE_CHECKING

from diagbase.extraction.domaine import DetectionRule
from diagbase.normalisation import strip_accents

if TYPE_CHECKING:
    from diagbase.domaines.contrat import Domain
    from diagbase.domaines.immobilier.types import TypeDiagnostic

MIN_SCORE = 4
# A rule this heavy is a report title (« Diagnostic de performance énergétique »), not a mention.
TITLE_WEIGHT = 10


def _domains(domaine: str | None) -> list[Domain]:
    """The domain ``domaine`` alone (``KeyError`` if unknown), or every domain."""
    from diagbase.domaines import DOMAINES

    return list(DOMAINES.values()) if domaine is None else [DOMAINES[domaine]]


def _rules(domaine: str | None = None) -> tuple[DetectionRule, ...]:
    """Patterns of every domain, in registry order (ties go to the first type matched)."""
    return tuple(rule for d in _domains(domaine) for rule in d.extraction.rules)


def _excluded(domaine: str | None = None) -> tuple[str, ...]:
    return tuple(pattern for d in _domains(domaine) for pattern in d.extraction.excluded)


def _fold(texte: str, domaine: str | None = None) -> str:
    folded = strip_accents(texte).lower()
    for pattern in _excluded(domaine):
        folded = re.sub(pattern, " ", folded)
    return folded


def code_scores(texte: str, domaine: str | None = None) -> dict[str, int]:
    """Score of each type code found in ``texte`` (types without any match are absent)."""
    folded = _fold(texte, domaine)
    scores: dict[str, int] = {}
    for rule in _rules(domaine):
        hits = len(re.findall(rule.pattern, folded))
        if hits:
            scores[rule.type_code] = scores.get(rule.type_code, 0) + rule.weight * min(hits, 3)
    return scores


def title_codes(texte: str, domaine: str | None = None) -> set[str]:
    """Type codes whose title (a rule of weight >= ``TITLE_WEIGHT``) appears in ``texte``."""
    folded = _fold(texte, domaine)
    return {
        rule.type_code
        for rule in _rules(domaine)
        if rule.weight >= TITLE_WEIGHT and re.search(rule.pattern, folded)
    }


def detect_code(texte: str, domaine: str | None = None) -> str | None:
    """Code of the type with the best score, if it reaches ``MIN_SCORE``."""
    scores = code_scores(texte, domaine)
    if not scores:
        return None
    best, score = max(scores.items(), key=lambda kv: kv[1])
    return best if score >= MIN_SCORE else None


# Real estate enumeration, at the edges only: the pipeline and the tests still compare
# members and read ``.value`` (Segment.type, the forced type). Everything else works on
# codes. Imported inside the function: the domain package loads the registry, which this
# module must not do when it is loaded.


def type_member(code: str) -> TypeDiagnostic:
    """The member of the real estate enumeration for ``code`` (``ValueError`` if unknown)."""
    from diagbase.domaines.immobilier.types import TypeDiagnostic

    return TypeDiagnostic(code)


def type_scores(texte: str) -> dict[TypeDiagnostic, int]:
    """Score of each type found in ``texte`` (types without any match are absent)."""
    return {type_member(code): score for code, score in code_scores(texte).items()}


def title_types(texte: str) -> set[TypeDiagnostic]:
    """Types whose report title (a rule of weight >= ``TITLE_WEIGHT``) appears in ``texte``."""
    return {type_member(code) for code in title_codes(texte)}


def detect_type(texte: str) -> TypeDiagnostic | None:
    code = detect_code(texte)
    return None if code is None else type_member(code)
