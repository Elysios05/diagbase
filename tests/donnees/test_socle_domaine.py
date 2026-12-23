"""Base of the showcase domains (issue #183): CommonExtraction, domain columns, migration."""

from __future__ import annotations

import os
import uuid
from pathlib import Path
from typing import Any, Literal, get_args, get_origin

import pytest
from pydantic import ValidationError
from sqlalchemy import create_engine, inspect, select, text
from sqlalchemy.orm import Session

from diagbase import models as m
from diagbase.bootstrap import sync_referentiel
from diagbase.domaines import DOMAINES, all_types
from diagbase.extraction.champs import COMMON_FIELDS, TYPE_KEY, CommonExtraction, Strict

# --- CommonExtraction ------------------------------------------------------------------------


def _same_field(schema: type[Strict], name: str) -> bool:
    mine, common = schema.model_fields[name], CommonExtraction.model_fields[name]
    return (
        mine.annotation == common.annotation
        and mine.is_required() == common.is_required()
        and mine.metadata == common.metadata
        and mine.get_default(call_default_factory=True)
        == common.get_default(call_default_factory=True)
    )


def test_champs_communs():
    assert COMMON_FIELDS == ("synthese", "niveau_confiance", "extrait_justificatif", "alertes")
    assert TYPE_KEY == "type_diagnostic"


@pytest.mark.parametrize("code", sorted(all_types()))
def test_tout_schema_du_registre_expose_les_champs_communs_et_la_cle_de_type(code: str):
    schema = all_types()[code].schema
    assert issubclass(schema, Strict)
    # The real estate schemas keep their own base (ExtractionBase), with the same 4 fields.
    for name in COMMON_FIELDS:
        assert name in schema.model_fields, name
        assert _same_field(schema, name), name
    key = schema.model_fields[TYPE_KEY]
    assert get_origin(key.annotation) is Literal
    assert get_args(key.annotation) == (code,)
    assert key.default == code


class _Exemple(CommonExtraction):
    type_diagnostic: Literal["EXEMPLE"] = "EXEMPLE"
    montant: float | None = None


def test_une_vitrine_herite_des_champs_communs():
    ok = _Exemple.model_validate(
        {"type_diagnostic": "EXEMPLE", "niveau_confiance": 0.8, "extrait_justificatif": "x"}
    )
    assert ok.alertes == [] and ok.synthese is None
    assert list(_Exemple.model_fields)[: len(COMMON_FIELDS)] == list(COMMON_FIELDS)
    with pytest.raises(ValidationError):  # confidence out of [0, 1]
        _Exemple.model_validate({"niveau_confiance": 1.5, "extrait_justificatif": "x"})
    with pytest.raises(ValidationError):  # Strict: unknown key refused
        _Exemple.model_validate({"niveau_confiance": 1, "extrait_justificatif": "x", "autre": 1})


# --- Domain columns ---------------------------------------------------------------------------


def test_types_diagnostic_domaine_par_defaut(session: Session):
    sync_referentiel(session)
    rows = session.scalars(select(m.TypeDiagnosticRow)).all()
    # sync_referentiel writes the domain of each type (#190); a type inserted without it
    # keeps the default (tested in the migration below).
    assert rows and {r.code: r.domaine for r in rows} == {
        t.code: d.code for d in DOMAINES.values() for t in d.types
    }
    assert {r.code for r in rows if r.domaine == "immobilier"} == {
        t.code for t in DOMAINES["immobilier"].types
    }


def test_rapport_domaine_facultatif(session: Session):
    r = m.Rapport(
        fichier_source="a.pdf",
        chemin_stockage="/tmp/a.pdf",
        empreinte_sha256="a" * 64,
        depose_par="t",
    )
    session.add(r)
    session.flush()
    assert r.domaine is None
    r.domaine = "immobilier"
    session.flush()
    assert session.scalar(select(m.Rapport.id).where(m.Rapport.domaine == "immobilier")) == r.id


# --- Migration 0011 ---------------------------------------------------------------------------


def _alembic(url: str, action: str, revision: str) -> None:
    from alembic import command
    from alembic.config import Config

    root = Path(__file__).resolve().parents[2]
    cfg = Config(str(root / "alembic.ini"))
    cfg.set_main_option("script_location", str(root / "alembic"))
    cfg.attributes["url"] = url
    cfg.attributes["configure_logger"] = False
    getattr(command, action)(cfg, revision)


def test_une_seule_tete_alembic():
    from alembic.config import Config
    from alembic.script import ScriptDirectory

    root = Path(__file__).resolve().parents[2]
    cfg = Config(str(root / "alembic.ini"))
    cfg.set_main_option("script_location", str(root / "alembic"))
    assert ScriptDirectory.from_config(cfg).get_heads() == ["0018"]


INSERT_RAPPORT = (
    "INSERT INTO rapports (fichier_source, chemin_stockage, empreinte_sha256, depose_le,"
    " depose_par, statut, retry_structure, retry_donnees, ocr_utilise, neutralisations,"
    " revu_par_humain, tokens_entree, tokens_sortie, cout_ia_estime, maj_le)"
    " VALUES ('a.pdf', '/tmp/a.pdf', :h, CURRENT_TIMESTAMP, 't', 'COMMITTED', 0, 0, false,"
    " '[]', false, 0, 0, 0, CURRENT_TIMESTAMP)"
)
INSERT_TYPE = (
    "INSERT INTO types_diagnostic (code, libelle, archetype, champs_obligatoires,"
    " regle_validite) VALUES ('DPE', 'DPE', 'valeur', '[]', '')"
)


def _montee_descente(url: str) -> None:
    eng = create_engine(url)
    try:
        _alembic(url, "upgrade", "0010")
        with eng.begin() as conn:  # rows that exist before the migration
            conn.execute(text(INSERT_RAPPORT), {"h": "a" * 64})
            conn.execute(text(INSERT_TYPE))

        _alembic(url, "upgrade", "head")
        with eng.begin() as conn:
            insp = inspect(conn)
            rapports = {c["name"]: c for c in insp.get_columns("rapports")}
            assert rapports["domaine"]["nullable"] is True
            # Indexed: alone since 0011, then as the first column of two indexes (0017, 0018).
            assert any(
                i["column_names"][0] == "domaine" for i in insp.get_indexes("rapports")
            )
            types = {c["name"]: c for c in insp.get_columns("types_diagnostic")}
            assert types["domaine"]["nullable"] is False
            assert conn.execute(text("SELECT domaine FROM rapports")).scalar() == "immobilier"
            assert conn.execute(text("SELECT domaine FROM types_diagnostic")).scalar() == (
                "immobilier"
            )
            # A type inserted without its domain gets the default.
            conn.execute(text(INSERT_TYPE.replace("'DPE', 'DPE'", "'X', 'X'")))
            assert (
                conn.execute(text("SELECT domaine FROM types_diagnostic WHERE code = 'X'")).scalar()
                == "immobilier"
            )
            # The view is back, unchanged, and still readable.
            assert "v_diagnostics_complets" in insp.get_view_names()
            conn.execute(text("SELECT * FROM v_diagnostics_complets")).all()
            conn.execute(text("DELETE FROM types_diagnostic WHERE code = 'X'"))

        _alembic(url, "downgrade", "0010")
        with eng.connect() as conn:
            insp = inspect(conn)
            assert "domaine" not in {c["name"] for c in insp.get_columns("rapports")}
            assert "domaine" not in {c["name"] for c in insp.get_columns("types_diagnostic")}
            assert "v_diagnostics_complets" in insp.get_view_names()
            assert conn.execute(text("SELECT count(*) FROM rapports")).scalar() == 1

        _alembic(url, "upgrade", "head")
        with eng.connect() as conn:
            assert conn.execute(text("SELECT domaine FROM rapports")).scalar() == "immobilier"
    finally:
        eng.dispose()


def test_migration_0011_sqlite(tmp_path: Path):
    _montee_descente(f"sqlite:///{tmp_path / 'mig.db'}")


@pytest.fixture
def base_pg() -> Any:
    admin_url = os.environ.get("DIAGBASE_TEST_PG_URL")
    if not admin_url:
        pytest.skip("DIAGBASE_TEST_PG_URL non définie")
    name = f"diagbase_socle_{uuid.uuid4().hex[:8]}"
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
def test_migration_0011_postgres(base_pg: str):
    from diagbase.views import READONLY_ROLE

    _montee_descente(base_pg)
    eng = create_engine(base_pg)
    try:
        with eng.connect() as conn:
            # The read-only role keeps reading the view, and only the view.
            can = "SELECT has_table_privilege(:r, :t, 'SELECT')"
            assert conn.execute(
                text(can), {"r": READONLY_ROLE, "t": "v_diagnostics_complets"}
            ).scalar()
            assert not conn.execute(text(can), {"r": READONLY_ROLE, "t": "rapports"}).scalar()
    finally:
        eng.dispose()


@pytest.mark.postgres
def test_role_lecture_sur_les_vues_de_plusieurs_domaines(
    base_pg: str, monkeypatch: pytest.MonkeyPatch
):
    """A second domain's view (here a stand-in, ``v_exemple``) is granted next to the real
    estate one; a view of the registry that does not exist yet is left out."""
    from types import SimpleNamespace

    from diagbase import views

    _alembic(base_pg, "upgrade", "head")
    monkeypatch.setitem(
        DOMAINES, "exemple", SimpleNamespace(view=SimpleNamespace(name="v_exemple"))
    )
    eng = create_engine(base_pg)
    can = "SELECT has_table_privilege(:r, :t, 'SELECT')"
    try:
        with eng.connect() as conn:
            if not conn.execute(
                text("SELECT 1 FROM pg_roles WHERE rolname = :r"), {"r": views.READONLY_ROLE}
            ).scalar():
                pytest.skip("rôle lecture seule absent (privilèges insuffisants)")
            # The showcases' views (migrations 0012, 0014, 0015) are registered and exist at head.
            showcases = ["v_factures", "v_baux", "v_controles_techniques"]
            assert views.registered_views(conn) == [views.VIEW_NAME, *showcases]
            conn.execute(text("CREATE VIEW v_exemple AS SELECT id FROM rapports"))
            assert views.registered_views(conn) == [views.VIEW_NAME, *showcases, "v_exemple"]
            views.create_readonly_role(conn, "lecture")
            for name in (views.VIEW_NAME, "v_exemple"):
                assert conn.execute(text(can), {"r": views.READONLY_ROLE, "t": name}).scalar()
            assert not conn.execute(text(can), {"r": views.READONLY_ROLE, "t": "rapports"}).scalar()
            # A partial list removes the other rights (REVOKE ALL first).
            views.create_readonly_role(conn, "lecture", views=["v_exemple"])
            assert not conn.execute(
                text(can), {"r": views.READONLY_ROLE, "t": views.VIEW_NAME}
            ).scalar()
            conn.rollback()
    finally:
        eng.dispose()
