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

from sqlalchemy import select
from sqlalchemy.orm import Session

from diagbase.domaines.contrat import ReferenceSpec
from diagbase.domaines.controle_technique.modeles import RefCentreControle

FICHIER = "centres_controle.csv"
COLUMNS = ["numero_agrement", "raison_sociale", "adresse", "ville", "agrement_fin"]


def _str(v: str | None) -> str | None:
    return v.strip() if v and v.strip() else None


def load(session: Session, directory: Path) -> dict[str, int]:
    """Load (replace) the centre registry; a missing file leaves the table untouched."""
    path = directory / FICHIER
    if not path.exists():
        return {"ref_centres_controle": 0}
    session.query(RefCentreControle).delete()
    nb = 0
    with path.open(encoding="utf-8") as fh:
        for row in csv.DictReader(fh):
            fin = _str(row.get("agrement_fin"))
            session.add(
                RefCentreControle(
                    numero_agrement=row["numero_agrement"].strip(),
                    raison_sociale=row["raison_sociale"].strip(),
                    adresse=_str(row.get("adresse")),
                    ville=_str(row.get("ville")),
                    agrement_fin=date.fromisoformat(fin) if fin else None,
                )
            )
            nb += 1
    session.flush()
    return {"ref_centres_controle": nb}


def is_loaded(session: Session) -> bool:
    """True once the centre registry has a row."""
    return session.scalar(select(RefCentreControle.id).limit(1)) is not None


REFERENCE = ReferenceSpec(load=load, is_loaded=is_loaded)
