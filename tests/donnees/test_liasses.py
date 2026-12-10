"""Bundles (``liasses``), report positions and migration 0008 (issue #102)."""

from __future__ import annotations

import os
import uuid
from pathlib import Path

import pytest
from sqlalchemy import create_engine, inspect, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from diagbase import models as m


def _liasse(empreinte: str = "a" * 64) -> m.Liasse:
    return m.Liasse(
        fichier_source="ddt_fictif.pdf",
        chemin_stockage="/tmp/ddt_fictif.pdf",
        empreinte_sha256=empreinte,
        nb_pages=12,
        depose_par="admin",
    )


def _rapport(empreinte: str, **kw: object) -> m.Rapport:
    return m.Rapport(
        fichier_source="r.pdf",
        chemin_stockage="/tmp/r.pdf",
        empreinte_sha256=empreinte,
        depose_par="admin",
        **kw,
    )


def test_rapports_rattaches_a_leur_liasse(session: Session):
    liasse = _liasse()
    liasse.rapports = [
        _rapport("b" * 64, pages_liasse_debut=1, pages_liasse_fin=5),
        _rapport("c" * 64, pages_liasse_debut=6, pages_liasse_fin=12),
    ]
    session.add(liasse)
    session.commit()

    lue = session.scalars(select(m.Liasse)).one()
    assert lue.depose_le is not None
    pages = sorted((r.pages_liasse_debut, r.pages_liasse_fin) for r in lue.rapports)
    assert pages == [(1, 5), (6, 12)]
    assert all(r.liasse_id == lue.id and r.liasse is lue for r in lue.rapports)


def test_rapport_seul_sans_liasse_ni_positions(session: Session):
    r = _rapport("d" * 64)
    session.add(r)
    session.commit()
    assert r.liasse is None and r.liasse_id is None
    assert r.positions is None
    assert r.pages_liasse_debut is None and r.pages_liasse_fin is None


def test_positions_aller_retour_json(session: Session):
    positions = {
        "bien.adresse": [
            {
                "page": 1,
                "x0": 72.0,
                "top": 140.5,
                "x1": 310.2,
                "bottom": 152.0,
                "largeur_page": 595.0,
                "hauteur_page": 842.0,
            }
        ],
        "resultat.points_controle[2].resultat": [
            {
                "page": 3,
                "x0": 400.0,
                "top": 500.0,
                "x1": 450.0,
                "bottom": 512.0,
                "largeur_page": 595.0,
                "hauteur_page": 842.0,
            }
        ],
    }
    r = _rapport("e" * 64, positions=positions)
    session.add(r)
    session.commit()
    session.expire_all()
    assert session.get(m.Rapport, r.id).positions == positions  # type: ignore[union-attr]


def test_empreinte_liasse_unique(session: Session):
    session.add(_liasse("f" * 64))
    session.commit()
    session.add(_liasse("f" * 64))
    with pytest.raises(IntegrityError):
        session.commit()
    session.rollback()


# --- Migration 0008 ------------------------------------------------------------------

NOUVELLES_COLONNES = {"positions", "liasse_id", "pages_liasse_debut", "pages_liasse_fin"}


def _alembic(url: str, action: str, revision: str) -> None:
    from alembic import command
    from alembic.config import Config

    root = Path(__file__).resolve().parents[2]
    cfg = Config(str(root / "alembic.ini"))
    cfg.set_main_option("script_location", str(root / "alembic"))
    cfg.attributes["url"] = url
    cfg.attributes["configure_logger"] = False
    getattr(command, action)(cfg, revision)


def _montee_descente(url: str) -> None:
    _alembic(url, "upgrade", "head")
    eng = create_engine(url)
    try:
        with eng.connect() as conn:
            insp = inspect(conn)
            colonnes = {c["name"] for c in insp.get_columns("rapports")}
            assert colonnes >= NOUVELLES_COLONNES
            assert {c["name"] for c in insp.get_columns("liasses")} == {
                "id",
                "fichier_source",
                "chemin_stockage",
                "empreinte_sha256",
                "nb_pages",
                "depose_le",
                "depose_par",
            }
            fks = insp.get_foreign_keys("rapports")
            assert any(fk["referred_table"] == "liasses" for fk in fks)
            assert "ix_rapports_liasse_id" in {i["name"] for i in insp.get_indexes("rapports")}

        _alembic(url, "downgrade", "0007")
        with eng.connect() as conn:
            insp = inspect(conn)
            assert "liasses" not in insp.get_table_names()
            assert not NOUVELLES_COLONNES & {c["name"] for c in insp.get_columns("rapports")}
            # The table rebuilt by batch mode on SQLite keeps its other constraints.
            assert {u["name"] for u in insp.get_unique_constraints("rapports")} >= {
                "uq_rapports_empreinte_sha256"
            }

        _alembic(url, "upgrade", "head")
        with eng.connect() as conn:
            assert "liasses" in inspect(conn).get_table_names()
    finally:
        eng.dispose()


def test_migration_0008_sqlite(tmp_path: Path):
    _montee_descente(f"sqlite:///{tmp_path / 'mig.db'}")


@pytest.mark.postgres
def test_migration_0008_postgres():
    admin_url = os.environ.get("DIAGBASE_TEST_PG_URL")
    if not admin_url:
        pytest.skip("DIAGBASE_TEST_PG_URL non définie")
    name = f"diagbase_liasses_{uuid.uuid4().hex[:8]}"
    admin = create_engine(admin_url, isolation_level="AUTOCOMMIT")
    with admin.connect() as conn:
        conn.exec_driver_sql(f'CREATE DATABASE "{name}"')
    try:
        _montee_descente(f"{admin_url.rsplit('/', 1)[0]}/{name}")
    finally:
        with admin.connect() as conn:
            conn.exec_driver_sql(f'DROP DATABASE IF EXISTS "{name}"')
        admin.dispose()
