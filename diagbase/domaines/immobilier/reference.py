"""Données: loads the reference CSV files of the real estate domain.

Phase 1 (P1-1): the loader is still :func:`diagbase.bootstrap.load_reference`, which a domain
must not import (bootstrap will walk the registry). P1-2 moves it here; until then the
functions below only say so.
"""

from __future__ import annotations

from pathlib import Path

from sqlalchemy.orm import Session

from diagbase.domaines.contrat import ReferenceSpec

MOVED_IN_P1_2 = "P1-2 : le chargement de la référence est encore dans diagbase.bootstrap"


def load(session: Session, directory: Path) -> dict[str, int]:
    raise NotImplementedError(MOVED_IN_P1_2)


def is_loaded(session: Session) -> bool:
    raise NotImplementedError(MOVED_IN_P1_2)


REFERENCE = ReferenceSpec(load=load, is_loaded=is_loaded)
