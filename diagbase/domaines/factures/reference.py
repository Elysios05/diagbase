"""Données: loads the reference registry of the suppliers (``fournisseurs.csv``).

The registry holds the official name of each supplier, keyed by its (fictitious) company
identifier. Documents often write the name differently (« VENTELUNE PAPETERIE SARL »,
« Pap. Ventelune » for « Papeterie Ventelune »): the quality engine compares the name through
the aliases learnt in review, which is the heart of this domain's demonstration.
"""

from __future__ import annotations

import csv
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from diagbase.domaines.contrat import ReferenceSpec
from diagbase.domaines.factures.modeles import RefFournisseur
from diagbase.models import PROVENANCE_CHARGEE, replace_loaded_rows

FICHIER = "fournisseurs.csv"
COLUMNS = ["identifiant", "raison_sociale", "tva_intracom", "adresse", "code_postal", "ville"]


def _str(v: str | None) -> str | None:
    return v.strip() if v and v.strip() else None


def _requis(row: dict[str, str | None], col: str) -> str:
    value = _str(row.get(col))
    if value is None:
        raise ValueError(f"la colonne « {col} » est obligatoire")
    return value


def depuis_csv(row: dict[str, str | None]) -> dict[str, Any]:
    """Column values of a ``ref_fournisseurs`` row from a CSV row (also the admin screen)."""
    return {
        "identifiant": _requis(row, "identifiant"),
        "raison_sociale": _requis(row, "raison_sociale"),
        "tva_intracom": _str(row.get("tva_intracom")),
        "adresse": _str(row.get("adresse")),
        "code_postal": _str(row.get("code_postal")),
        "ville": _str(row.get("ville")),
    }


def vers_csv(f: RefFournisseur) -> dict[str, str]:
    return {c: getattr(f, c) or "" for c in COLUMNS}


def load(session: Session, directory: Path) -> dict[str, int]:
    """Load (replace) the supplier registry; a missing file leaves the table untouched. The
    rows learnt in review are kept (a loaded row replaces a learnt one with the same key)."""
    path = directory / FICHIER
    if not path.exists():
        return {"ref_fournisseurs": 0}
    with path.open(encoding="utf-8") as fh:
        rows = [depuis_csv(row) for row in csv.DictReader(fh)]
    replace_loaded_rows(session, RefFournisseur, "identifiant", rows)
    session.flush()
    return {"ref_fournisseurs": len(rows)}


def is_loaded(session: Session) -> bool:
    """True once the supplier registry has a row loaded from the CSV file (#219)."""
    query = select(RefFournisseur.id).where(RefFournisseur.provenance == PROVENANCE_CHARGEE)
    return session.scalar(query.limit(1)) is not None


REFERENCE = ReferenceSpec(load=load, is_loaded=is_loaded)
