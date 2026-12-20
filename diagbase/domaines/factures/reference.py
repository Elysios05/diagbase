"""Données: loads the reference registry of the suppliers (``fournisseurs.csv``).

The registry holds the official name of each supplier, keyed by its (fictitious) company
identifier. Documents often write the name differently (« VENTELUNE PAPETERIE SARL »,
« Pap. Ventelune » for « Papeterie Ventelune »): the quality engine compares the name through
the aliases learnt in review, which is the heart of this domain's demonstration.
"""

from __future__ import annotations

import csv
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from diagbase.domaines.contrat import ReferenceSpec
from diagbase.domaines.factures.modeles import RefFournisseur

FICHIER = "fournisseurs.csv"
COLUMNS = ["identifiant", "raison_sociale", "tva_intracom", "adresse", "code_postal", "ville"]


def _str(v: str | None) -> str | None:
    return v.strip() if v and v.strip() else None


def load(session: Session, directory: Path) -> dict[str, int]:
    """Load (replace) the supplier registry; a missing file leaves the table untouched."""
    path = directory / FICHIER
    if not path.exists():
        return {"ref_fournisseurs": 0}
    session.query(RefFournisseur).delete()
    nb = 0
    with path.open(encoding="utf-8") as fh:
        for row in csv.DictReader(fh):
            session.add(
                RefFournisseur(
                    identifiant=row["identifiant"].strip(),
                    raison_sociale=row["raison_sociale"].strip(),
                    tva_intracom=_str(row.get("tva_intracom")),
                    adresse=_str(row.get("adresse")),
                    code_postal=_str(row.get("code_postal")),
                    ville=_str(row.get("ville")),
                )
            )
            nb += 1
    session.flush()
    return {"ref_fournisseurs": nb}


def is_loaded(session: Session) -> bool:
    """True once the supplier registry has a row."""
    return session.scalar(select(RefFournisseur.id).limit(1)) is not None


REFERENCE = ReferenceSpec(load=load, is_loaded=is_loaded)
