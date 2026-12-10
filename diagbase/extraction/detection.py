"""Detection of the diagnostic type from the PDF text; the type routes prompt + schema.

Phrases are matched from the most specific to the most general, and a few phrases are
excluded first (a DPE mentions « gaz à effet de serre », which is not a gas report).
"""

from __future__ import annotations

import re

from diagbase.normalisation import strip_accents
from diagbase.referentiel import TypeDiagnostic

# (pattern, type, weight). Titles weigh more than incidental mentions.
_RULES: list[tuple[str, TypeDiagnostic, int]] = [
    (r"performance energetique", TypeDiagnostic.DPE, 10),
    (r"\bdpe\b", TypeDiagnostic.DPE, 4),
    (r"etiquette (energie|climat)|classe energie|cl\. en\.", TypeDiagnostic.DPE, 3),
    (r"installation\s+interieure\s+d\W{0,3}electricite", TypeDiagnostic.ELECTRICITE, 10),
    (r"\belec\.", TypeDiagnostic.ELECTRICITE, 4),
    (r"installation\s+interieure\s+de\s+gaz", TypeDiagnostic.GAZ, 10),
    (r"\bgaz\b", TypeDiagnostic.GAZ, 1),
    (r"exposition au plomb|\bcrep\b", TypeDiagnostic.PLOMB, 10),
    (r"\bplomb\b", TypeDiagnostic.PLOMB, 2),
    (r"reperage (des materiaux .{0,40})?amiante|reperage amiante", TypeDiagnostic.AMIANTE, 10),
    (r"amiante", TypeDiagnostic.AMIANTE, 2),
    (r"termites|insectes xylophages", TypeDiagnostic.TERMITES, 10),
    (r"etat des risques et pollutions", TypeDiagnostic.ERP, 12),
    (r"\berp\b|zone de sismicite|potentiel radon", TypeDiagnostic.ERP, 4),
    (r"loi carrez|superficie privative", TypeDiagnostic.CARREZ, 12),
    (r"\bcarrez\b", TypeDiagnostic.CARREZ, 4),
]
_EXCLUDE = [r"gaz a effet de serre", r"emis\. ges", r"emissions ges"]
MIN_SCORE = 4
# A rule this heavy is a report title (« Diagnostic de performance énergétique »), not a mention.
TITLE_WEIGHT = 10


def _fold(texte: str) -> str:
    folded = strip_accents(texte).lower()
    for pattern in _EXCLUDE:
        folded = re.sub(pattern, " ", folded)
    return folded


def type_scores(texte: str) -> dict[TypeDiagnostic, int]:
    """Score of each type found in ``texte`` (types without any match are absent)."""
    folded = _fold(texte)
    scores: dict[TypeDiagnostic, int] = {}
    for pattern, code, weight in _RULES:
        hits = len(re.findall(pattern, folded))
        if hits:
            scores[code] = scores.get(code, 0) + weight * min(hits, 3)
    return scores


def title_types(texte: str) -> set[TypeDiagnostic]:
    """Types whose report title (a rule of weight >= ``TITLE_WEIGHT``) appears in ``texte``."""
    folded = _fold(texte)
    return {
        code
        for pattern, code, weight in _RULES
        if weight >= TITLE_WEIGHT and re.search(pattern, folded)
    }


def detect_type(texte: str) -> TypeDiagnostic | None:
    scores = type_scores(texte)
    if not scores:
        return None
    best, score = max(scores.items(), key=lambda kv: kv[1])
    return best if score >= MIN_SCORE else None
