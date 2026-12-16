"""Données: loads the reference CSV files of the real estate domain.

``biens.csv`` and ``diagnostiqueurs.csv`` fill ``ref_biens`` and ``ref_diagnostiqueurs``; the
quality engine checks the extracted property and diagnostician against them.
"""

from __future__ import annotations

import csv
from datetime import date
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from diagbase import models as m
from diagbase.domaines.contrat import ReferenceSpec
from diagbase.normalisation import normalize_address


def _int(v: str | None) -> int | None:
    return int(v) if v and v.strip() else None


def _float(v: str | None) -> float | None:
    return float(v.replace(",", ".")) if v and v.strip() else None


def _str(v: str | None) -> str | None:
    return v.strip() if v and v.strip() else None


def load(session: Session, directory: Path) -> dict[str, int]:
    """Load (replace) the reference registry; a missing file leaves its table untouched."""
    nb_biens = nb_diag = 0
    biens_csv = directory / "biens.csv"
    if biens_csv.exists():
        session.query(m.RefBien).delete()
        with biens_csv.open(encoding="utf-8") as fh:
            for row in csv.DictReader(fh):
                session.add(
                    m.RefBien(
                        ref_bien=row["ref_bien"],
                        adresse=row["adresse"],
                        adresse_normalisee=normalize_address(row["adresse"], row["code_postal"]),
                        code_postal=_str(row.get("code_postal")),
                        ville=_str(row.get("ville")),
                        type_bien=_str(row.get("type_bien")),
                        annee_construction=_int(row.get("annee_construction")),
                        surface=_float(row.get("surface_m2")),
                        lot=_str(row.get("lot")),
                        reference_cadastrale=_str(row.get("reference_cadastrale")),
                    )
                )
                nb_biens += 1
    diag_csv = directory / "diagnostiqueurs.csv"
    if diag_csv.exists():
        session.query(m.RefDiagnostiqueur).delete()
        with diag_csv.open(encoding="utf-8") as fh:
            for row in csv.DictReader(fh):
                fin = _str(row.get("certification_valide_jusqu_au"))
                session.add(
                    m.RefDiagnostiqueur(
                        raison_sociale=row["raison_sociale"].strip(),
                        numero_certification=row["numero_certification"].strip(),
                        organisme_certificateur=_str(row.get("organisme_certificateur")),
                        certification_valide_jusqu_au=date.fromisoformat(fin) if fin else None,
                    )
                )
                nb_diag += 1
    session.flush()
    return {"ref_biens": nb_biens, "ref_diagnostiqueurs": nb_diag}


def is_loaded(session: Session) -> bool:
    """True once the property registry has a row (the test ``diagbase demo`` already uses)."""
    return session.scalar(select(m.RefBien.id).limit(1)) is not None


REFERENCE = ReferenceSpec(load=load, is_loaded=is_loaded)
