"""What a domain gives the pipeline (docs/domaines.md §2.2). Leaf module.

``Rapport`` comes from :mod:`diagbase.models`, which only depends on configuration and the
database layer (no service), so importing it here is safe.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from pydantic import BaseModel
from sqlalchemy.orm import Session

from diagbase.models import Rapport


@dataclass(frozen=True)
class CommitSpec:
    # Writes one validated extraction into the domain tables, applying the identity key
    # (re-filing updates, never duplicates) and computing validity. The caller commits.
    commit: Callable[[Session, Rapport, BaseModel], None]
