"""Pipeline: writes one real estate extraction into the domain tables.

Phase 1 (P1-1): calls the existing :func:`diagbase.pipeline.versement.commit_extraction`.
P1-5 moves that code here and the pipeline dispatches through the registry.
"""

from __future__ import annotations

from pydantic import BaseModel
from sqlalchemy.orm import Session

from diagbase.extraction.schemas import ExtractionBase
from diagbase.models import Rapport
from diagbase.pipeline.domaine import CommitSpec
from diagbase.pipeline.versement import commit_extraction


def commit(session: Session, rapport: Rapport, ex: BaseModel) -> None:
    # The contract speaks of any Pydantic model; this domain only handles its own schemas.
    if not isinstance(ex, ExtractionBase):
        raise TypeError(f"extraction immobilière attendue, reçu {type(ex).__name__}")
    commit_extraction(session, rapport, ex)


COMMIT = CommitSpec(commit=commit)
