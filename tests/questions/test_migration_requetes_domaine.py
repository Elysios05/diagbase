"""Migration 0016: ``requetes.domaine`` (nullable, indexed), up / down / up on SQLite and on
PostgreSQL when ``DIAGBASE_TEST_PG_URL`` is set (issue #201)."""

from __future__ import annotations

import os
import uuid
from collections.abc import Iterator
from pathlib import Path

import pytest
from sqlalchemy import create_engine, inspect, text

ROOT = Path(__file__).resolve().parents[2]
INSERT = (
    "INSERT INTO requetes (horodatage, utilisateur, question, sql, accepte)"
    " VALUES (CURRENT_TIMESTAMP, 'lecteur', 'Combien de DPE ?', 'SELECT 1', true)"
)


def _alembic(url: str, action: str, revision: str) -> None:
    from alembic import command
    from alembic.config import Config

    cfg = Config(str(ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(ROOT / "alembic"))
    cfg.attributes["url"] = url
    cfg.attributes["configure_logger"] = False
    getattr(command, action)(cfg, revision)


def _montee_descente(url: str) -> None:
    eng = create_engine(url)
    try:
        _alembic(url, "upgrade", "0015")
        with eng.begin() as conn:  # a query logged before the choice of a domain
            conn.execute(text(INSERT))
            conn.execute(
                text(
                    "INSERT INTO retours_requetes (requete_id, utilisateur, verdict, cree_le)"
                    " VALUES (1, 'lecteur', 'juste', CURRENT_TIMESTAMP)"
                )
            )

        _alembic(url, "upgrade", "head")
        with eng.begin() as conn:
            insp = inspect(conn)
            colonnes = {c["name"]: c for c in insp.get_columns("requetes")}
            assert colonnes["domaine"]["nullable"] is True
            assert "ix_requetes_domaine" in {i["name"] for i in insp.get_indexes("requetes")}
            # The old row has no domain (read as real estate); its feedback is still there.
            assert conn.execute(text("SELECT domaine FROM requetes")).scalar() is None
            assert conn.execute(text("SELECT count(*) FROM retours_requetes")).scalar() == 1
            conn.execute(text("UPDATE requetes SET domaine = 'factures'"))
            # The views are untouched.
            assert "v_factures" in insp.get_view_names()

        _alembic(url, "downgrade", "0015")
        with eng.connect() as conn:
            insp = inspect(conn)
            assert "domaine" not in {c["name"] for c in insp.get_columns("requetes")}
            assert conn.execute(text("SELECT count(*) FROM requetes")).scalar() == 1
            assert conn.execute(text("SELECT count(*) FROM retours_requetes")).scalar() == 1

        _alembic(url, "upgrade", "head")
        with eng.connect() as conn:
            assert conn.execute(text("SELECT domaine FROM requetes")).scalar() is None
    finally:
        eng.dispose()


def test_migration_0016_sqlite(tmp_path: Path) -> None:
    _montee_descente(f"sqlite:///{tmp_path / 'mig.db'}")


@pytest.fixture
def base_pg() -> Iterator[str]:
    admin_url = os.environ.get("DIAGBASE_TEST_PG_URL")
    if not admin_url:
        pytest.skip("DIAGBASE_TEST_PG_URL non définie")
    name = f"diagbase_requetes_{uuid.uuid4().hex[:8]}"
    admin = create_engine(admin_url, isolation_level="AUTOCOMMIT")
    with admin.connect() as conn:
        conn.exec_driver_sql(f'CREATE DATABASE "{name}"')
    try:
        yield f"{admin_url.rsplit('/', 1)[0]}/{name}"
    finally:
        with admin.connect() as conn:
            conn.exec_driver_sql(f'DROP DATABASE IF EXISTS "{name}"')
        admin.dispose()


@pytest.mark.postgres
def test_migration_0016_postgres(base_pg: str) -> None:
    _montee_descente(base_pg)
