"""Commit ("versement") of a validated extraction: moved to the real estate domain (P1-5).

The code lives in :mod:`diagbase.domaines.immobilier.versement`; the pipeline files a report
through the registry (``domain_of_type(code).commit.commit``). This module re-exports the moved
names until P1-10.
"""

from __future__ import annotations

from diagbase.domaines.immobilier.versement import (
    VersementError,
    commit_extraction,
    upsert_bien,
    upsert_diagnostiqueur,
)

__all__ = ["VersementError", "commit_extraction", "upsert_bien", "upsert_diagnostiqueur"]
