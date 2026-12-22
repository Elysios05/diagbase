"""What a domain gives the benchmark (docs/domaines.md §2.2). Leaf module (Qualité)."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy.orm import Session


@dataclass
class Score:
    ok: int = 0
    total: int = 0

    def add(self, good: bool) -> None:
        self.ok += int(good)
        self.total += 1

    @property
    def pct(self) -> float:
        return 100 * self.ok / self.total if self.total else 0.0


def same_value(a: Any, b: Any) -> bool:
    """Default comparison of the simulated reviewer: same text up to case and spaces, numbers
    to the millionth; ``None`` never matches. (A contract module imports nothing of the
    project: a domain that needs a finer comparison gives its own ``values_match``.)"""
    if a is None or b is None:
        return False
    if isinstance(a, int | float) and isinstance(b, int | float):
        return abs(float(a) - float(b)) < 1e-6
    return " ".join(str(a).split()).casefold() == " ".join(str(b).split()).casefold()


# Limits of the benchmark that hold for every domain (section « Limites » of the report).
LIMIT_MOCK_RETRIES = (
    "Les reprises du mode mock sont déterministes : relancer ne change pas le résultat. "
    "Elles restent comptées dans le coût, comme elles le seraient avec un vrai modèle."
)
LIMIT_DATA_RETRIES = (
    "Les reprises « données » (section 2) rejouent une extraction identique en mode mock ; "
    "avec un vrai modèle, elles ont une chance de corriger une lecture."
)
LIMIT_PERFECT_REVIEWER = (
    "Le relecteur simulé ne se trompe jamais ; un humain réel peut créer un mauvais alias "
    "(supprimable en administration)."
)


@dataclass(frozen=True)
class ReportTexts:
    """Domain wording of the benchmark report (``diagbase.benchmark.to_markdown``). The
    defaults are generic; a domain overrides what it can say more precisely."""

    # « ### Par type de … » in section 1.
    type_label: str = "document"
    # Section 4: heading of the counts (« Diagnostics », « Factures »…) and first words of
    # its introduction (« Factures versées », followed by « (vue `v_…`) »).
    committed_label: str = "Documents"
    committed_intro: str = "Documents versés"
    # Appended to the introduction of section 1: how list rows are paired. Empty: nothing.
    pairing: str = ""
    # Localisation by field (section 1): how coded values and dates are looked for.
    located_as: str = "Les dates sont cherchées sous leur format imprimé."
    # Section 2: why reports go to review.
    review_reasons: str = (
        "Les rapports en revue le sont pour un désaccord avec la base de référence ou un "
        "écart écrit dans le document : la règle « fiabilité d'abord » les fait arbitrer par "
        "un humain."
    )
    # Section 4: what the canonical truth is, between parentheses, then the tolerance.
    canonical: str = "noms de la référence, unités canoniques"
    tolerance: str = "Tolérance de 5 % sur les nombres."
    # Bullets of « Limites », in order.
    limits: tuple[str, ...] = (LIMIT_MOCK_RETRIES, LIMIT_DATA_RETRIES, LIMIT_PERFECT_REVIEWER)


@dataclass(frozen=True)
class BenchmarkSpec:
    field_kinds: dict[str, str]  # measured field -> unit kind (see QualitySpec.units)
    # (session, ground truth by file name) -> one score per checked column of the view.
    check_committed: Callable[[Session, dict[str, dict[str, Any]]], dict[str, Score]]
    # Optional measures of ``diagbase.benchmark.run`` that this domain supports ("liasses":
    # bundles, "scans_abimes": damaged scans). The others are never asked of the domain.
    options: frozenset[str] = frozenset()
    # Simulated reviewer: does a value equal the canonical one? (the domain's tolerance).
    values_match: Callable[[Any, Any], bool] = same_value
    # Simulated reviewer: required fields that may be missing from a document; when a
    # blocking error names one, the reviewer reads it on the document and types it.
    manual_fields: tuple[str, ...] = ()
    report: ReportTexts = field(default_factory=ReportTexts)
