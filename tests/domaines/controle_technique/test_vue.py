"""View ``v_controles_techniques`` and migration 0015 (up / down / up, SQLite; PostgreSQL when
available)."""

from __future__ import annotations

import os
import uuid
from collections.abc import Iterator
from pathlib import Path

import pytest
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.orm import Session

from diagbase import models as m
from diagbase.domaines.controle_technique import DOMAIN
from diagbase.domaines.controle_technique.versement import commit_extraction
from diagbase.domaines.controle_technique.vue import VIEW_COLUMNS, VIEW_NAME, view_sql
from tests.domaines.controle_technique.aides import as_extraction, extraction, favorable

TABLES = {
    "vehicules",
    "centres_controle",
    "ref_centres_controle",
    "controles_techniques",
    "defaillances",
}


def _rapport(session: Session, nom: str = "ct_0001.pdf") -> m.Rapport:
    r = m.Rapport(
        fichier_source=nom,
        chemin_stockage=f"/tmp/{nom}",
        empreinte_sha256=nom.ljust(64, "c")[:64],
        depose_par="test",
        statut=m.Statut.COMMITTED.value,
        score_qualite=88,
    )
    session.add(r)
    session.flush()
    return r


def test_vue_une_ligne_par_controle(session: Session):
    commit_extraction(session, _rapport(session), extraction())
    session.commit()
    rows = session.execute(text(f"SELECT * FROM {VIEW_NAME}")).mappings().all()
    assert len(rows) == 1
    row = rows[0]
    assert list(row.keys()) == list(VIEW_COLUMNS)
    assert row["type_document"] == "CT_PERIODIQUE"
    assert row["type_libelle"] == "Contrôle technique périodique"
    assert row["resultat"] == "DEFAVORABLE_MAJEURE"
    assert (row["nb_defaillances"], row["nb_defaillances_majeures"]) == (2, 1)
    assert row["nb_defaillances_critiques"] == 0
    assert row["immatriculation"] == "ZU-389-FJ" and row["marque"] == "Aurévia"
    assert row["centre"] == "Contrôle Auto du Brisemarre" and row["ville_centre"] == "Brisemarre"
    assert str(row["date_validite"])[:10] == "2026-05-02"
    # 2026-05-02 is in the past whatever the day the test runs (the demo ends in 2026).
    assert bool(row["est_valide"]) is False and row["expire_dans_jours"] < 0
    assert row["fichier_source"] == "ct_0001.pdf" and row["score_qualite"] == 88


def test_validite_inconnue_dans_la_vue(session: Session):
    p = favorable("CT_CONTRE_VISITE", controle_initial=None)
    commit_extraction(session, _rapport(session), as_extraction(p))
    session.commit()
    row = session.execute(text(f"SELECT * FROM {VIEW_NAME}")).mappings().one()
    assert row["date_validite"] is None and row["est_valide"] is None
    assert row["expire_dans_jours"] is None


def test_types_du_domaine_dans_le_catalogue(session: Session):
    rows = dict(session.execute(text("SELECT code, domaine FROM types_diagnostic")).all())
    assert rows["CT_PERIODIQUE"] == rows["CT_CONTRE_VISITE"] == "controle_technique"
    assert rows["FACTURE"] == "factures" and rows["DPE"] == "immobilier"


def test_libelles_de_toutes_les_colonnes():
    assert set(DOMAIN.column_labels) == set(VIEW_COLUMNS)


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
            uniques = {u["name"] for u in insp.get_unique_constraints("controles_techniques")}
            assert "uq_controles_identite" in uniques
        _alembic(url, "downgrade", "0014")
        with eng.connect() as conn:
            insp = inspect(conn)
            assert not TABLES & set(insp.get_table_names())
            assert VIEW_NAME not in insp.get_view_names()
            assert {"v_factures", "v_baux", "v_diagnostics_complets"} <= set(insp.get_view_names())
        _alembic(url, "upgrade", "head")
        with eng.connect() as conn:
            assert VIEW_NAME in inspect(conn).get_view_names()
    finally:
        eng.dispose()


def test_migration_0015_sqlite(tmp_path: Path):
    _montee_descente(f"sqlite:///{tmp_path / 'mig.db'}")


@pytest.fixture
def base_pg() -> Iterator[str]:
    admin_url = os.environ.get("DIAGBASE_TEST_PG_URL")
    if not admin_url:
        pytest.skip("DIAGBASE_TEST_PG_URL non définie")
    name = f"diagbase_ct_{uuid.uuid4().hex[:8]}"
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
def test_migration_0015_postgres_et_droit_de_lecture(base_pg: str):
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
            for view in (VIEW_NAME, "v_factures", "v_baux", "v_diagnostics_complets"):
                assert conn.execute(text(can), {"r": READONLY_ROLE, "t": view}).scalar(), view
            assert not conn.execute(
                text(can), {"r": READONLY_ROLE, "t": "controles_techniques"}
            ).scalar()
    finally:
        eng.dispose()
