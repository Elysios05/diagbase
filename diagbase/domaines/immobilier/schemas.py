"""Extraction: AI output models of the real estate types.

Phase 1 (P1-1): re-export of :mod:`diagbase.extraction.schemas`, keyed by type code. The
models themselves move here in P1-3a.
"""

from __future__ import annotations

from pydantic import BaseModel

from diagbase.extraction import schemas

SCHEMAS: dict[str, type[BaseModel]] = {code.value: model for code, model in schemas.SCHEMAS.items()}
