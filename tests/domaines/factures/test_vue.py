"""View ``v_factures`` and migration 0012 (up / down / up, SQLite; PostgreSQL when available)."""

from __future__ import annotations

import os
import uuid
from collections.abc import Iterator
from pathlib import Path

import pytest
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.orm import Session

from diagbase import models as m
from diagbase.domaines.factures import DOMAIN
from diagbase.domaines.factures.versement import commit_extraction
from diagbase.domaines.factures.vue import VIEW_COLUMNS, VIEW_NAME, view_sql
from tests.domaines.factures.aides import extraction

TABLES = {"fournisseurs", "ref_fournisseurs", "factures", "lignes_facture"}


def _rapport(session: Session) -> m.Rapport:
    r = m.Rapport(
        fichier_source="facture_0001.pdf",
        chemin_stockage="/tmp/f.pdf",
        empreinte_sha256="f" * 64,
        depose_par="test",
        statut=m.Statut.COMMITTED.value,
        score_qualite=91,
    )
    session.add(r)
    session.flush()
    return r


def test_vue_une_ligne_par_document(session: Session):
    commit_extraction(session, _rapport(session), extraction(date_echeance="2000-01-31"))
    session.commit()
    rows = session.execute(text(f"SELECT * FROM {VIEW_NAME}")).mappings().all()
    assert len(rows) == 1
    row = rows[0]
    assert list(row.keys()) == list(VIEW_COLUMNS)
    assert row["type_document"] == "FACTURE" and row["type_libelle"] == "Facture fournisseur"
    assert row["fournisseur"] == "Papeterie Ventelune" and row["ville"] == "Valbrune"
    assert (row["total_ht"], row["total_ttc"], row["nb_lignes"]) == (55.0, 66.0, 2)
    assert bool(row["echeance_depassee"]) is True and row["echeance_dans_jours"] < 0
    assert row["fichier_source"] == "facture_0001.pdf" and row["score_qualite"] == 91


def test_types_du_domaine_dans_le_catalogue(session: Session):
    rows = dict(session.execute(text("SELECT code, domaine FROM types_diagnostic")).all())
    assert rows["FACTURE"] == rows["AVOIR"] == "factures"
    assert rows["DPE"] == "immobilier"


def test_version_inconnue_refusee():
    assert DOMAIN.view.version == 1
    with pytest.raises(ValueError):
        view_sql("sqlite", 2)


def _alembic(url: str, action: str, revision: str) -> None:
    from alembic import command
    from alembic.config import Config

    root = Path(__file__).resolve().parents[3]
    cfg = Config(str(root / "alembic.ini"))
    cfg.set_main_option("script_location", str(root / "alembic"))
    cfg.attributes["url"] = url
    cfg.attributes["configure_logger"] = False
    getattr(command, action)(cfg, revision)


def _montee_descente(url: str) -> None:
    eng = create_engine(url)
    try:
        _alembic(url, "upgrade", "head")
        with eng.connect() as conn:
            insp = inspect(conn)
            assert set(insp.get_table_names()) >= TABLES
            assert {VIEW_NAME, "v_diagnostics_complets"} <= set(insp.get_view_names())
            assert conn.execute(text(f"SELECT * FROM {VIEW_NAME}")).all() == []
            uniques = {u["name"] for u in insp.get_unique_constraints("factures")}
            assert "uq_factures_identite" in uniques
        _alembic(url, "downgrade", "0011")
        with eng.connect() as conn:
            insp = inspect(conn)
            assert not TABLES & set(insp.get_table_names())
            assert VIEW_NAME not in insp.get_view_names()
            assert "v_diagnostics_complets" in insp.get_view_names()
        _alembic(url, "upgrade", "head")
        with eng.connect() as conn:
            assert VIEW_NAME in inspect(conn).get_view_names()
    finally:
        eng.dispose()


def test_migration_0012_sqlite(tmp_path: Path):
    _montee_descente(f"sqlite:///{tmp_path / 'mig.db'}")


@pytest.fixture
def base_pg() -> Iterator[str]:
    admin_url = os.environ.get("DIAGBASE_TEST_PG_URL")
    if not admin_url:
        pytest.skip("DIAGBASE_TEST_PG_URL non définie")
    name = f"diagbase_factures_{uuid.uuid4().hex[:8]}"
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
def test_migration_0012_postgres_et_droit_de_lecture(base_pg: str):
    from diagbase.views import READONLY_ROLE

    _montee_descente(base_pg)
    eng = create_engine(base_pg)
    can = "SELECT has_table_privilege(:r, :t, 'SELECT')"
    try:
        with eng.connect() as conn:
            if not conn.execute(
                text("SELECT 1 FROM pg_roles WHERE rolname = :r"), {"r": READONLY_ROLE}
            ).scalar():
                pytest.skip("rôle lecture seule absent (privilèges insuffisants)")
            assert conn.execute(text(can), {"r": READONLY_ROLE, "t": VIEW_NAME}).scalar()
            assert conn.execute(
                text(can), {"r": READONLY_ROLE, "t": "v_diagnostics_complets"}
            ).scalar()
            assert not conn.execute(text(can), {"r": READONLY_ROLE, "t": "factures"}).scalar()
    finally:
        eng.dispose()
