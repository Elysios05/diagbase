"""What a domain gives the benchmark (docs/domaines.md §2.2). Leaf module (Qualité)."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from sqlalchemy.orm import Session


@dataclass(frozen=True)
class BenchmarkSpec:
    field_kinds: dict[str, str]  # measured field -> unit kind (see QualitySpec.units)
    # (session, ground truth by file name) -> one score per checked column. The score type
    # still lives in diagbase.benchmark (``Score``); P1-9 moves it here and narrows ``Any``.
    check_committed: Callable[[Session, dict[str, dict[str, Any]]], dict[str, Any]]
