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
    # Sum or mean of a numeric column instead of rows or a count: ("SUM" | "AVG", column,
    # label), e.g. ("SUM", "total_ttc", "Total TTC").
    measure: tuple[str, str, str] | None = None
    # The question only asks for an order (« les plus grosses factures »): understood as such.
    order_asked: bool = False
    notes: list[str] = field(default_factory=list)

    def add(self, cond: exp.Expression, phrase: str) -> None:
        self.conditions.append(cond)
        self.phrases.append(phrase)


# A detector reads the analysis and the dictionary of real values, and adds conditions.
Detector = Callable[[Analysis, dict[str, Any]], None]


@dataclass(frozen=True)
class Wording:
    """French words of the engine's reformulation for one domain (P3-2).

    ``noun`` heads the answer (« Nombre de factures », « Factures — … »); ``latest`` and
    ``only_latest`` agree in gender with it; ``hint`` ends the message shown when no
    criterion was recognised.
    """

    noun: str = "documents"
    latest: str = "documents les plus récents"
    only_latest: str = "le plus récent uniquement"
    hint: str = "Précisez par exemple un type de document ou une date."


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
    # Order of a list when no detector chose one, e.g. (("date_visite", True),) = newest first.
    default_order: tuple[tuple[str, bool], ...] = ()
    wording: Wording = field(default_factory=Wording)
    # City column of the view: fills the ``{ville}`` placeholder of the examples.
    city_column: str | None = None
