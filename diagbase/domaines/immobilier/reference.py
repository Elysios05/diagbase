"""Données: loads the reference CSV files of the real estate domain.

``biens.csv`` and ``diagnostiqueurs.csv`` fill ``ref_biens`` and ``ref_diagnostiqueurs``; the
quality engine checks the extracted property and diagnostician against them.
"""

from __future__ import annotations

import csv
from datetime import date
from pathlib import Path
from typing import Any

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


BIENS_CSV = "biens.csv"
DIAGNOSTIQUEURS_CSV = "diagnostiqueurs.csv"
COLONNES_BIENS = [
    "ref_bien",
    "adresse",
    "code_postal",
    "ville",
    "type_bien",
    "annee_construction",
    "surface_m2",
    "lot",
    "reference_cadastrale",
]
COLONNES_DIAGNOSTIQUEURS = [
    "raison_sociale",
    "numero_certification",
    "organisme_certificateur",
    "certification_valide_jusqu_au",
]


def _requis(row: dict[str, str | None], col: str) -> str:
    value = _str(row.get(col))
    if value is None:
        raise ValueError(f"la colonne « {col} » est obligatoire")
    return value


def bien_depuis_csv(row: dict[str, str | None]) -> dict[str, Any]:
    """Column values of a ``ref_biens`` row from a CSV row (also used by the admin screen)."""
    adresse = _requis(row, "adresse")
    code_postal = _str(row.get("code_postal"))
    try:
        annee = _int(row.get("annee_construction"))
        surface = _float(row.get("surface_m2"))
    except ValueError:
        raise ValueError("année de construction et surface doivent être des nombres") from None
    return {
        "ref_bien": _requis(row, "ref_bien"),
        "adresse": adresse,
        "adresse_normalisee": normalize_address(adresse, code_postal or ""),
        "code_postal": code_postal,
        "ville": _str(row.get("ville")),
        "type_bien": _str(row.get("type_bien")),
        "annee_construction": annee,
        "surface": surface,
        "lot": _str(row.get("lot")),
        "reference_cadastrale": _str(row.get("reference_cadastrale")),
    }


def bien_vers_csv(b: m.RefBien) -> dict[str, str]:
    surface = "" if b.surface is None else f"{b.surface:g}"
    return {
        "ref_bien": b.ref_bien,
        "adresse": b.adresse,
        "code_postal": b.code_postal or "",
        "ville": b.ville or "",
        "type_bien": b.type_bien or "",
        "annee_construction": "" if b.annee_construction is None else str(b.annee_construction),
        "surface_m2": surface,
        "lot": b.lot or "",
        "reference_cadastrale": b.reference_cadastrale or "",
    }


def diagnostiqueur_depuis_csv(row: dict[str, str | None]) -> dict[str, Any]:
    fin = _str(row.get("certification_valide_jusqu_au"))
    try:
        jusqu_au = date.fromisoformat(fin) if fin else None
    except ValueError:
        raise ValueError("date de fin de certification attendue au format AAAA-MM-JJ") from None
    return {
        "raison_sociale": _requis(row, "raison_sociale"),
        "numero_certification": _requis(row, "numero_certification"),
        "organisme_certificateur": _str(row.get("organisme_certificateur")),
        "certification_valide_jusqu_au": jusqu_au,
    }


def diagnostiqueur_vers_csv(d: m.RefDiagnostiqueur) -> dict[str, str]:
    fin = d.certification_valide_jusqu_au
    return {
        "raison_sociale": d.raison_sociale,
        "numero_certification": d.numero_certification,
        "organisme_certificateur": d.organisme_certificateur or "",
        "certification_valide_jusqu_au": fin.isoformat() if fin else "",
    }


def load(session: Session, directory: Path) -> dict[str, int]:
    """Load (replace) the reference registry; a missing file leaves its table untouched. The
    rows learnt in review are kept (a loaded row replaces a learnt one with the same key)."""
    nb_biens = nb_diag = 0
    biens_csv = directory / BIENS_CSV
    if biens_csv.exists():
        with biens_csv.open(encoding="utf-8") as fh:
            biens = [bien_depuis_csv(row) for row in csv.DictReader(fh)]
        m.replace_loaded_rows(session, m.RefBien, "ref_bien", biens)
        nb_biens = len(biens)
    diag_csv = directory / DIAGNOSTIQUEURS_CSV
    if diag_csv.exists():
        with diag_csv.open(encoding="utf-8") as fh:
            diags = [diagnostiqueur_depuis_csv(row) for row in csv.DictReader(fh)]
        m.replace_loaded_rows(session, m.RefDiagnostiqueur, "numero_certification", diags)
        nb_diag = len(diags)
    session.flush()
    return {"ref_biens": nb_biens, "ref_diagnostiqueurs": nb_diag}


def is_loaded(session: Session) -> bool:
    """True once both registries (properties and diagnosticians) have a row loaded from the
    CSV files (decision #171: the diagnosticians count too; learnt rows do not, #219)."""
    return all(
        session.scalar(select(t.id).where(t.provenance == m.PROVENANCE_CHARGEE).limit(1))
        is not None
        for t in (m.RefBien, m.RefDiagnostiqueur)
    )


REFERENCE = ReferenceSpec(load=load, is_loaded=is_loaded)
