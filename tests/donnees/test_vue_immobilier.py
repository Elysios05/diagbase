"""Données: view of the real estate domain and read-only role over several views (P1-6a, #141)."""

from __future__ import annotations

import os
import uuid
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import create_engine, event, text
from sqlalchemy.exc import DBAPIError

from diagbase import views
from diagbase.domaines import DOMAINES, get_domain
from diagbase.domaines.immobilier.vue import VIEW


def test_the_spec_describes_the_frozen_view() -> None:
    assert VIEW.name == views.VIEW_NAME
    assert VIEW.columns is views.VIEW_COLUMNS
    assert VIEW.version == views.VIEW_VERSION == 3
    for dialect in ("sqlite", "postgresql"):
        for version in (1, 2, 3):
            assert VIEW.sql(dialect, version) == views.view_sql(dialect, version)


def test_the_registry_exposes_the_view() -> None:
    assert get_domain("immobilier").view is VIEW
    # The real estate view comes first; each domain has its own (#190: v_factures, #195: v_baux).
    names = [d.view.name for d in DOMAINES.values()]
    assert names[0] == views.VIEW_NAME and len(set(names)) == len(names)


def test_a_bad_view_name_is_refused_before_any_sql() -> None:
    eng = create_engine("sqlite://")
    try:
        with eng.connect() as conn:
            with pytest.raises(ValueError, match="nom de vue invalide"):
                views.create_readonly_role(conn, "x", views=["v; DROP TABLE rapports"])
            # SQLite has no role: nothing happens, with or without a list.
            views.create_readonly_role(conn, "x")
            views.create_readonly_role(conn, "x", views=[views.VIEW_NAME])
    finally:
        eng.dispose()


def _alembic(url: str, action: str, revision: str) -> None:
    from alembic import command
    from alembic.config import Config

    root = Path(__file__).resolve().parents[2]
    cfg = Config(str(root / "alembic.ini"))
    cfg.set_main_option("script_location", str(root / "alembic"))
    cfg.attributes["url"] = url
    cfg.attributes["configure_logger"] = False
    getattr(command, action)(cfg, revision)


@pytest.fixture
def base_pg() -> Iterator[str]:
    admin_url = os.environ.get("DIAGBASE_TEST_PG_URL")
    if not admin_url:
        pytest.skip("DIAGBASE_TEST_PG_URL non définie")
    name = f"diagbase_vue_{uuid.uuid4().hex[:8]}"
    admin = create_engine(admin_url, isolation_level="AUTOCOMMIT")
    with admin.connect() as conn:
        conn.exec_driver_sql(f'CREATE DATABASE "{name}"')
    try:
        yield f"{admin_url.rsplit('/', 1)[0]}/{name}"
    finally:
        with admin.connect() as conn:
            conn.exec_driver_sql(f'DROP DATABASE IF EXISTS "{name}"')
        admin.dispose()


def _can_read_view(conn: Any) -> bool:
    conn.execute(text("SAVEPOINT lecture"))
    conn.execute(text(f"SET ROLE {views.READONLY_ROLE}"))
    try:
        conn.execute(text(f"SELECT count(*) FROM {views.VIEW_NAME}"))
        return True
    except DBAPIError as exc:
        assert "permission denied" in str(exc)
        return False
    finally:
        conn.execute(text("ROLLBACK TO SAVEPOINT lecture"))
        conn.execute(text("RESET ROLE"))


@pytest.mark.postgres
def test_role_reads_the_views_it_is_given(base_pg: str) -> None:
    _alembic(base_pg, "upgrade", "head")
    eng = create_engine(base_pg)
    try:
        with eng.connect() as conn:
            exists = conn.execute(
                text("SELECT 1 FROM pg_roles WHERE rolname = :r"), {"r": views.READONLY_ROLE}
            ).scalar()
            if not exists:
                pytest.skip("rôle lecture seule absent (privilèges insuffisants)")
            # Since #190, #195 and #194, the showcases' views exist at head too.
            showcases = ["v_factures", "v_baux", "v_controles_techniques"]
            assert views.registered_views(conn) == [views.VIEW_NAME, *showcases]
            assert _can_read_view(conn)

            views.create_readonly_role(conn, "lecture", views=[])
            assert not _can_read_view(conn)

            # Default: the views of the registry. Same GRANT as before P1-6a.
            grants: list[str] = []

            def keep_grants(*args: Any) -> None:
                statement = args[2]
                if statement.startswith("GRANT SELECT"):
                    grants.append(statement)

            event.listen(eng, "before_cursor_execute", keep_grants)
            try:
                views.create_readonly_role(conn, "lecture")
            finally:
                event.remove(eng, "before_cursor_execute", keep_grants)
            assert grants == [
                f"GRANT SELECT ON {name} TO {views.READONLY_ROLE}"
                for name in (views.VIEW_NAME, *showcases)
            ]
            assert _can_read_view(conn)

            # A view of the registry that does not exist (yet) is left out.
            views.drop_views(conn)
            assert views.registered_views(conn) == showcases
            views.create_readonly_role(conn, "lecture")
            conn.rollback()
    finally:
        eng.dispose()
