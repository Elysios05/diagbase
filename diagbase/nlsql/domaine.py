"""What a domain gives the question translator (docs/domaines.md §2.2). Leaf module.

The translator's analysis object is still the private ``_Analyse`` class of
:mod:`diagbase.nlsql.translator`. Until P1-7 makes it public, :class:`Analysis` describes it
as a :class:`typing.Protocol` (the attributes a detector may read or write).
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Protocol


class Analysis(Protocol):
    """What the mock translator understood so far from one question."""

    question: str
    folded: str  # question without accents, lower case
    types: list[str]
    notes: list[str]

    def add(self, cond: Any, phrase: str) -> None: ...  # cond: a sqlglot condition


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
