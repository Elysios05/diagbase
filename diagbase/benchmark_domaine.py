"""What a domain gives the benchmark (docs/domaines.md §2.2). Leaf module (Qualité)."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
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


@dataclass(frozen=True)
class BenchmarkSpec:
    field_kinds: dict[str, str]  # measured field -> unit kind (see QualitySpec.units)
    # (session, ground truth by file name) -> one score per checked column of the view.
    check_committed: Callable[[Session, dict[str, dict[str, Any]]], dict[str, Score]]
    # Optional measures of ``diagbase.benchmark.run`` that this domain supports ("liasses":
    # bundles, "scans_abimes": damaged scans). The others are never asked of the domain.
    options: frozenset[str] = frozenset()
