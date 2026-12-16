"""Qualité: checks of the committed rows of the real estate domain.

Phase 1 (P1-1): :mod:`diagbase.benchmark` runs the whole pipeline, so a domain must not import
it. ``FIELD_KINDS`` is copied (a test checks it equals ``benchmark.FIELD_KIND``) and the
check of the committed rows is still ``benchmark.measure_base``; P1-9 moves both here.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from diagbase.benchmark_domaine import BenchmarkSpec

FIELD_KINDS: dict[str, str] = {
    "consommation_energie": "energie_surfacique",
    "emissions_ges": "ges_surfacique",
    "concentration_max": "plomb_surfacique",
    "surface": "surface",
}


def check_committed(session: Session, by_file: dict[str, dict[str, Any]]) -> dict[str, Any]:
    raise NotImplementedError("P1-9 : ce contrôle est encore benchmark.measure_base")


BENCHMARK = BenchmarkSpec(field_kinds=FIELD_KINDS, check_committed=check_committed)
