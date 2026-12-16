"""What a domain gives the quality engine and the review (docs/domaines.md §2.2).

Leaf module: it imports nothing from the project except the schema building blocks.

``Check``, ``Critere`` and ``CheckContext`` are still defined in :mod:`diagbase.quality.engine`
(``CheckContext`` is its private ``_Context``). They move here in P1-4a; until then they are
described by :class:`typing.Protocol` classes: a ``Protocol`` lists the attributes a value must
have, without importing the real class (importing ``engine`` here would create a cycle as
soon as the engine reads the domain registry).
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from typing import Any, Protocol

from pydantic import BaseModel

from diagbase.extraction.schemas import Mesure


class Check(Protocol):
    """One verification of a criterion (real class: ``quality.engine.Check``)."""

    libelle: str
    ok: bool
    detail: str
    champs: list[str]


class Critere(Protocol):
    """A weighted criterion of the score (real class: ``quality.engine.Critere``)."""

    code: str
    libelle: str
    poids: int
    checks: list[Any]  # list of Check


class CheckContext(Protocol):
    """Comparison helpers of one evaluation (real class: ``quality.engine._Context``)."""

    def compare(
        self,
        critere: Any,
        champ: str,
        ia: Any,
        ref: Any,
        equal: bool,
        reference: str | None = None,
    ) -> None: ...

    def same_text(self, champ: str, ia: Any, ref: Any) -> bool: ...


# (label, field path, value, lower bound, upper bound) of one plausibility range.
Plausibility = tuple[str, str, float | None, float, float]
# (field path, measure as written, unit kind) of one measure to convert.
MeasureToCheck = tuple[str, Mesure | None, str]


@dataclass(frozen=True)
class QualitySpec:
    alias_fields: tuple[str, ...]  # identity fields: disagreement = human arbitration
    review_fields: tuple[str, ...]
    numeric_fields: dict[str, type]
    field_labels: dict[str, str]  # "bien.ville" -> "ville du bien"
    units: dict[str, tuple[str, dict[str, float]]]  # kind -> (canonical unit, factors)
    standardisations: dict[str, Callable[[str], str]]  # field path -> standard spelling
    # field path -> guard(variant, canonical, confirmation reason) -> reason to journal or
    # None; raises when the alias needs an explicit confirmation (issue #74). §2.2 had two
    # arguments; the existing guard needs the reviewer's reason as well.
    alias_guards: dict[str, Callable[[str, str, str | None], str | None]]
    blockers: Callable[[BaseModel], list[str]]
    measures: Callable[[BaseModel], list[MeasureToCheck]]
    consistency: Callable[[BaseModel, Critere, list[str]], None]
    reference: Callable[[CheckContext, Critere, BaseModel], None]
    plausibility: Callable[[BaseModel, date], list[Plausibility]]
