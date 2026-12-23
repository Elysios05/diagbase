"""Données: loads the reference registry of the test centres (``centres_controle.csv``).

The registry holds the official name of each centre, keyed by its (fictitious) agreement
number, and the end date of its agreement when it has one. Documents often write the name
differently (« CTA BRISEMARRE », « Ctrl. Auto Brisemarre » for « Contrôle Auto du
Brisemarre »): the quality engine compares the name through the aliases learnt in review.
"""

from __future__ import annotations

import csv
from datetime import date
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from diagbase.domaines.contrat import ReferenceSpec
from diagbase.domaines.controle_technique.modeles import RefCentreControle
from diagbase.models import PROVENANCE_CHARGEE, replace_loaded_rows

FICHIER = "centres_controle.csv"
COLUMNS = ["numero_agrement", "raison_sociale", "adresse", "ville", "agrement_fin"]


def _str(v: str | None) -> str | None:
    return v.strip() if v and v.strip() else None


def _requis(row: dict[str, str | None], col: str) -> str:
    value = _str(row.get(col))
    if value is None:
        raise ValueError(f"la colonne « {col} » est obligatoire")
    return value


def depuis_csv(row: dict[str, str | None]) -> dict[str, Any]:
    """Column values of a ``ref_centres_controle`` row from a CSV row (also the admin screen)."""
    fin = _str(row.get("agrement_fin"))
    try:
        agrement_fin = date.fromisoformat(fin) if fin else None
    except ValueError:
        raise ValueError("fin d'agrément attendue au format AAAA-MM-JJ") from None
    return {
        "numero_agrement": _requis(row, "numero_agrement"),
        "raison_sociale": _requis(row, "raison_sociale"),
        "adresse": _str(row.get("adresse")),
        "ville": _str(row.get("ville")),
        "agrement_fin": agrement_fin,
    }


def vers_csv(c: RefCentreControle) -> dict[str, str]:
    return {
        "numero_agrement": c.numero_agrement,
        "raison_sociale": c.raison_sociale,
        "adresse": c.adresse or "",
        "ville": c.ville or "",
        "agrement_fin": c.agrement_fin.isoformat() if c.agrement_fin else "",
    }


def load(session: Session, directory: Path) -> dict[str, int]:
    """Load (replace) the centre registry; a missing file leaves the table untouched. The rows
    learnt in review are kept (a loaded row replaces a learnt one with the same key)."""
    path = directory / FICHIER
    if not path.exists():
        return {"ref_centres_controle": 0}
    with path.open(encoding="utf-8") as fh:
        rows = [depuis_csv(row) for row in csv.DictReader(fh)]
    replace_loaded_rows(session, RefCentreControle, "numero_agrement", rows)
    session.flush()
    return {"ref_centres_controle": len(rows)}


def is_loaded(session: Session) -> bool:
    """True once the centre registry has a row loaded from the CSV file (#219)."""
    query = select(RefCentreControle.id).where(RefCentreControle.provenance == PROVENANCE_CHARGEE)
    return session.scalar(query.limit(1)) is not None


REFERENCE = ReferenceSpec(load=load, is_loaded=is_loaded)
