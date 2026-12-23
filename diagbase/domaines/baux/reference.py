"""Données: loads the reference registry of the landlords (``bailleurs.csv``).

The registry holds the official name and address of each landlord, keyed by its (fictitious)
company identifier. Leases often write the name of a property company differently
(« S.C.I. LES TILLEULS », « Société civile immobilière des Tilleuls » for « SCI des
Tilleuls »): the quality engine compares the name through the aliases learnt in review, and the
address through ``normalize_address`` and ``similarity``.
"""

from __future__ import annotations

import csv
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from diagbase.domaines.baux.modeles import RefBailleur
from diagbase.domaines.contrat import ReferenceSpec
from diagbase.models import PROVENANCE_CHARGEE, replace_loaded_rows

FICHIER = "bailleurs.csv"
COLUMNS = ["identifiant", "nom", "adresse"]


def _str(v: str | None) -> str | None:
    return v.strip() if v and v.strip() else None


def _requis(row: dict[str, str | None], col: str) -> str:
    value = _str(row.get(col))
    if value is None:
        raise ValueError(f"la colonne « {col} » est obligatoire")
    return value


def depuis_csv(row: dict[str, str | None]) -> dict[str, Any]:
    """Column values of a ``ref_bailleurs`` row from a CSV row (also the admin screen)."""
    return {
        "identifiant": _requis(row, "identifiant"),
        "nom": _requis(row, "nom"),
        "adresse": _str(row.get("adresse")),
    }


def vers_csv(b: RefBailleur) -> dict[str, str]:
    return {c: getattr(b, c) or "" for c in COLUMNS}


def load(session: Session, directory: Path) -> dict[str, int]:
    """Load (replace) the landlord registry; a missing file leaves the table untouched. The
    rows learnt in review are kept (a loaded row replaces a learnt one with the same key)."""
    path = directory / FICHIER
    if not path.exists():
        return {"ref_bailleurs": 0}
    with path.open(encoding="utf-8") as fh:
        rows = [depuis_csv(row) for row in csv.DictReader(fh)]
    replace_loaded_rows(session, RefBailleur, "identifiant", rows)
    session.flush()
    return {"ref_bailleurs": len(rows)}


def is_loaded(session: Session) -> bool:
    """True once the landlord registry has a row loaded from the CSV file (#219)."""
    query = select(RefBailleur.id).where(RefBailleur.provenance == PROVENANCE_CHARGEE)
    return session.scalar(query.limit(1)) is not None


REFERENCE = ReferenceSpec(load=load, is_loaded=is_loaded)
