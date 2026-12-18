"""Generic building blocks of a document type (SPEC §2): archetype and validity rule.

The document types themselves are declared by each domain (real estate:
:mod:`diagbase.domaines.immobilier.types`) and read through the registry
(:func:`diagbase.domaines.all_types`). Leaf module: it imports nothing from the project.
"""

from __future__ import annotations

import enum
from dataclasses import dataclass
from datetime import date


class Archetype(enum.StrEnum):
    BINAIRE = "binaire"
    VALEUR = "valeur"
    COMPOSITE = "composite"


@dataclass(frozen=True)
class ValidityRule:
    """Validity duration in months. ``None`` = unlimited.

    ``months_if_positive`` applies when the binary/value result is positive (presence of
    asbestos, lead above threshold, anomalies...), ``months`` otherwise.
    """

    months: int | None
    months_if_positive: int | None = None
    description: str = ""

    def is_unlimited(self, positive: bool | None) -> bool:
        """Unlimited validity is granted only when the result is *known* to allow it."""
        if self.months_if_positive is not None:
            return positive is False and self.months is None
        return self.months is None

    def compute(self, date_visite: date | None, positive: bool | None) -> date | None:
        if date_visite is None:
            return None
        if self.months_if_positive is not None and positive is None:
            return None  # result unknown: validity unknown
        months = self.months_if_positive if positive and self.months_if_positive else self.months
        if months is None:
            return None
        return add_months(date_visite, months)


def add_months(d: date, months: int) -> date:
    y, m = divmod(d.month - 1 + months, 12)
    year, month = d.year + y, m + 1
    for day in (d.day, 30, 29, 28):
        try:
            return date(year, month, day)
        except ValueError:
            continue
    raise ValueError(d)  # pragma: no cover
