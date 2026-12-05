"""Idempotent bootstrapping: type catalogue, reference registry (CSV), demo accounts."""

from __future__ import annotations

import csv
from datetime import date
from pathlib import Path

from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from diagbase import models as m
from diagbase.db import Base
from diagbase.normalisation import normalize_address
from diagbase.referentiel import TYPES
from diagbase.security import hash_password
from diagbase.views import create_views


def create_schema(engine: Engine) -> None:
    """Create tables + views directly (tests / SQLite dev). Production uses Alembic."""
    Base.metadata.create_all(engine)
    with engine.begin() as conn:
        create_views(conn)


def migrate(url: str) -> None:
    """Run ``alembic upgrade head`` programmatically."""
    from alembic import command
    from alembic.config import Config

    root = Path(__file__).resolve().parent.parent
    cfg = Config(str(root / "alembic.ini"))
    cfg.set_main_option("script_location", str(root / "alembic"))
    cfg.attributes["url"] = url
    cfg.attributes["configure_logger"] = False
    command.upgrade(cfg, "head")


def sync_referentiel(session: Session) -> int:
    """Upsert the ``types_diagnostic`` table from :data:`diagbase.referentiel.TYPES`."""
    for code, t in TYPES.items():
        row = session.get(m.TypeDiagnosticRow, code.value) or m.TypeDiagnosticRow(code=code.value)
        row.libelle = t.libelle
        row.archetype = t.archetype.value
        row.champs_obligatoires = list(t.champs_obligatoires)
        row.validite_mois = t.validite.months
        row.validite_mois_si_positif = t.validite.months_if_positive
        row.regle_validite = t.validite.description
        row.unite_canonique = t.unite_canonique
        session.add(row)
    session.flush()
    return len(TYPES)


def _int(v: str | None) -> int | None:
    return int(v) if v and v.strip() else None


def _float(v: str | None) -> float | None:
    return float(v.replace(",", ".")) if v and v.strip() else None


def _str(v: str | None) -> str | None:
    return v.strip() if v and v.strip() else None


def load_reference(session: Session, directory: Path) -> tuple[int, int]:
    """Load (replace) the reference registry from ``biens.csv`` and ``diagnostiqueurs.csv``."""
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
    return nb_biens, nb_diag


DEMO_USERS = [
    ("lecteur", "Léa Lecture", m.Role.LECTEUR),
    ("relecteur", "Rémi Relecture", m.Role.RELECTEUR),
    ("admin", "Ada Administration", m.Role.ADMIN),
]


def ensure_demo_users(session: Session) -> None:
    """Demo accounts (password = login). Never use in production."""
    for login, nom, role in DEMO_USERS:
        if session.scalar(select(m.Utilisateur).where(m.Utilisateur.login == login)) is None:
            session.add(
                m.Utilisateur(
                    login=login, nom=nom, role=role.value, mot_de_passe_hash=hash_password(login)
                )
            )
    session.flush()
