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

from sqlalchemy import select
from sqlalchemy.orm import Session

from diagbase.domaines.baux.modeles import RefBailleur
from diagbase.domaines.contrat import ReferenceSpec

FICHIER = "bailleurs.csv"
COLUMNS = ["identifiant", "nom", "adresse"]


def load(session: Session, directory: Path) -> dict[str, int]:
    """Load (replace) the landlord registry; a missing file leaves the table untouched."""
    path = directory / FICHIER
    if not path.exists():
        return {"ref_bailleurs": 0}
    session.query(RefBailleur).delete()
    nb = 0
    with path.open(encoding="utf-8") as fh:
        for row in csv.DictReader(fh):
            adresse = (row.get("adresse") or "").strip()
            session.add(
                RefBailleur(
                    identifiant=row["identifiant"].strip(),
                    nom=row["nom"].strip(),
                    adresse=adresse or None,
                )
            )
            nb += 1
    session.flush()
    return {"ref_bailleurs": nb}


def is_loaded(session: Session) -> bool:
    """True once the landlord registry has a row."""
    return session.scalar(select(RefBailleur.id).limit(1)) is not None


REFERENCE = ReferenceSpec(load=load, is_loaded=is_loaded)
