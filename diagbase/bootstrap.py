"""Idempotent bootstrapping: type catalogue, reference registry (CSV), demo accounts.

The types and the reference loaders come from the domain registry (:mod:`diagbase.domaines`).
"""

from __future__ import annotations

from pathlib import Path

from sqlalchemy import Engine, select, text
from sqlalchemy.orm import Session

from diagbase import models as m
from diagbase.db import Base
from diagbase.domaines import DOMAINES, all_types
from diagbase.security import hash_password
from diagbase.views import VIEW_NAME, create_views


def create_schema(engine: Engine) -> None:
    """Create tables + views directly (tests / SQLite dev). Production uses Alembic.

    The domains' ORM tables are registered on ``Base`` when the registry is imported (above);
    the view of every domain is created at its current version."""
    Base.metadata.create_all(engine)
    with engine.begin() as conn:
        create_views(conn)  # the real estate view (diagbase.views)
        for domain in DOMAINES.values():
            if domain.view.name == VIEW_NAME:
                continue
            conn.execute(text(f"DROP VIEW IF EXISTS {domain.view.name}"))
            conn.execute(text(domain.view.sql(conn.dialect.name, domain.view.version)))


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
    """Upsert the ``types_diagnostic`` table from the document types of every domain."""
    types = all_types()
    domaine_of = {t.code: d.code for d in DOMAINES.values() for t in d.types}
    for code, t in types.items():
        row = session.get(m.TypeDiagnosticRow, code) or m.TypeDiagnosticRow(code=code)
        row.domaine = domaine_of[code]
        row.libelle = t.libelle
        row.archetype = t.archetype.value
        row.champs_obligatoires = list(t.champs_obligatoires)
        row.validite_mois = t.validite.months if t.validite else None
        row.validite_mois_si_positif = t.validite.months_if_positive if t.validite else None
        row.regle_validite = t.validite.description if t.validite else ""
        row.unite_canonique = t.unite_canonique
        session.add(row)
    session.flush()
    return len(types)


def load_reference(session: Session, directory: Path) -> tuple[int, int]:
    """Load (replace) the reference registry of every domain from the CSV files of ``directory``.

    Returns the number of reference properties and diagnosticians loaded (real estate domain);
    the other domains' registries are loaded too (their files may be absent: tables untouched).
    """
    counts: dict[str, int] = {}
    for domain in DOMAINES.values():
        counts |= domain.reference.load(session, directory)
    return counts["ref_biens"], counts["ref_diagnostiqueurs"]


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
