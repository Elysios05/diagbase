"""What a domain gives the question translator (docs/domaines.md §2.2). Leaf module.

:class:`Analysis` is what the mock translator understood so far from one question; a domain's
detectors read it and add conditions to it. The engine (:mod:`diagbase.nlsql.moteur`) runs
the detectors of a :class:`QuestionSpec` in order, then builds the SQL.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from sqlglot import exp


@dataclass
class Analysis:
    """What the mock translator understood so far from one question."""

    question: str
    folded: str  # question without accents, lower case (same offsets as ``question``)
    conditions: list[exp.Expression] = field(default_factory=list)
    phrases: list[str] = field(default_factory=list)
    types: list[str] = field(default_factory=list)
    order: list[tuple[str, bool]] = field(default_factory=list)  # (column, desc)
    limit: int | None = None
    count: bool = False
    group: tuple[str, str] | None = None
    notes: list[str] = field(default_factory=list)

    def add(self, cond: exp.Expression, phrase: str) -> None:
        self.conditions.append(cond)
        self.phrases.append(phrase)


# A detector reads the analysis and the dictionary of real values, and adds conditions.
Detector = Callable[[Analysis, dict[str, Any]], None]


@dataclass(frozen=True)
class QuestionSpec:
    subject: str  # "des diagnostics immobiliers" (AI prompt)
    examples: tuple[str, ...]  # suggestions; "{ville}" filled from real values
    dictionary_columns: tuple[str, ...]
    date_columns: tuple[str, ...]
    expert_columns: tuple[str, ...]
    detectors: tuple[Detector, ...]  # mock understanding, in this order
    columns_for: Callable[[list[str]], list[str]]  # columns shown per type
    variant_columns: tuple[str, ...]  # text columns whose spelling variants are offered
