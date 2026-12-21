"""View ``v_baux`` and migration 0014 (up / down / up, SQLite; PostgreSQL when available)."""

from __future__ import annotations

import os
import uuid
from collections.abc import Iterator
from pathlib import Path

import pytest
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.orm import Session

from diagbase import models as m
from diagbase.bootstrap import sync_referentiel
from diagbase.domaines.baux import DOMAIN
from diagbase.domaines.baux.versement import commit_extraction
from diagbase.domaines.baux.vue import VIEW_COLUMNS, VIEW_NAME, view_sql
from tests.domaines.baux.aides import extraction

TABLES = {"bailleurs", "ref_bailleurs", "baux", "locataires_bail"}


def _rapport(session: Session) -> m.Rapport:
    r = m.Rapport(
        fichier_source="bail_0001.pdf",
        chemin_stockage="/tmp/b.pdf",
        empreinte_sha256="b" * 64,
        depose_par="test",
        statut=m.Statut.COMMITTED.value,
        score_qualite=88,
    )
    session.add(r)
    session.flush()
    return r


def test_vue_une_ligne_par_bail(session: Session):
    commit_extraction(
        session, _rapport(session), extraction(date_signature="2000-01-10", date_effet="2000-02-01")
    )
    session.commit()
    rows = session.execute(text(f"SELECT * FROM {VIEW_NAME}")).mappings().all()
    assert len(rows) == 1
    row = rows[0]
    assert list(row.keys()) == list(VIEW_COLUMNS)
    assert row["type_document"] == "BAIL_VIDE"
    assert row["type_libelle"] == "Bail d'habitation (logement vide)"
    assert row["bailleur"] == "SCI des Tilleuls"
    assert row["locataires"] == "Mme Ondine Calvérac, M. Basile Morvaneau"
    assert row["nb_locataires"] == 2
    assert str(row["date_fin"])[:10] == "2003-02-01"
    assert row["expire_dans_jours"] < 0  # ended long ago
    assert row["loyer_m2"] == pytest.approx(13.0)
    assert (row["loyer_hc"], row["duree_mois"]) == (650.0, 36)
    assert row["fichier_source"] == "bail_0001.pdf" and row["score_qualite"] == 88


def test_types_du_domaine_dans_le_catalogue(session: Session):
    rows = dict(session.execute(text("SELECT code, domaine FROM types_diagnostic")).all())
    assert rows["BAIL_VIDE"] == rows["BAIL_MEUBLE"] == "baux"
    assert rows["DPE"] == "immobilier" and rows["FACTURE"] == "factures"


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
            assert {VIEW_NAME, "v_factures", "v_diagnostics_complets"} <= set(insp.get_view_names())
            assert conn.execute(text(f"SELECT * FROM {VIEW_NAME}")).all() == []
            uniques = {u["name"] for u in insp.get_unique_constraints("baux")}
            assert "uq_baux_identite" in uniques
        _alembic(url, "downgrade", "0012")
        with eng.connect() as conn:
            insp = inspect(conn)
            assert not TABLES & set(insp.get_table_names())
            assert VIEW_NAME not in insp.get_view_names()
            assert {"v_factures", "v_diagnostics_complets"} <= set(insp.get_view_names())
        _alembic(url, "upgrade", "head")
        with eng.connect() as conn:
            assert VIEW_NAME in inspect(conn).get_view_names()
    finally:
        eng.dispose()


def test_migration_0014_sqlite(tmp_path: Path):
    _montee_descente(f"sqlite:///{tmp_path / 'mig.db'}")


@pytest.fixture
def base_pg() -> Iterator[str]:
    admin_url = os.environ.get("DIAGBASE_TEST_PG_URL")
    if not admin_url:
        pytest.skip("DIAGBASE_TEST_PG_URL non définie")
    name = f"diagbase_baux_{uuid.uuid4().hex[:8]}"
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
def test_migration_0014_postgres_vue_et_droit_de_lecture(base_pg: str):
    from diagbase.views import READONLY_ROLE

    _montee_descente(base_pg)
    eng = create_engine(base_pg)
    can = "SELECT has_table_privilege(:r, :t, 'SELECT')"
    try:
        with Session(eng) as session:
            # The view computes on PostgreSQL too (string_agg, date difference, division).
            sync_referentiel(session)
            commit_extraction(session, _rapport(session), extraction())
            session.commit()
            row = session.execute(text(f"SELECT * FROM {VIEW_NAME}")).mappings().one()
            assert row["locataires"] == "Mme Ondine Calvérac, M. Basile Morvaneau"
            assert isinstance(row["expire_dans_jours"], int)
            assert row["loyer_m2"] == pytest.approx(13.0)
        with eng.connect() as conn:
            if not conn.execute(
                text("SELECT 1 FROM pg_roles WHERE rolname = :r"), {"r": READONLY_ROLE}
            ).scalar():
                pytest.skip("rôle lecture seule absent (privilèges insuffisants)")
            assert conn.execute(text(can), {"r": READONLY_ROLE, "t": VIEW_NAME}).scalar()
            assert conn.execute(text(can), {"r": READONLY_ROLE, "t": "v_factures"}).scalar()
            assert not conn.execute(text(can), {"r": READONLY_ROLE, "t": "baux"}).scalar()
    finally:
        eng.dispose()
