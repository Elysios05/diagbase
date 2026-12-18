"""Extraction: AI output models of the real estate types.

Re-export of the models still defined in :mod:`diagbase.extraction.schemas`, keyed by type
code. They cannot move here yet: loading this module runs the registry, which imports
``pipeline.versement``, which imports the models at load time (import cycle, see #140). They
move once ``domaines/immobilier/versement.py`` no longer imports ``pipeline.versement`` when it
is loaded (P1-5 or an authorised one-line change).
"""

from __future__ import annotations

from pydantic import BaseModel

from diagbase.extraction import schemas

SCHEMAS: dict[str, type[BaseModel]] = {code.value: model for code, model in schemas.SCHEMAS.items()}
