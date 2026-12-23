"""Migration 0021 (issue #215): the webhook tables come and go, one Alembic head; on
PostgreSQL, a delivery is queued by a transition and sent (rows claimed FOR UPDATE SKIP LOCKED)."""

from __future__ import annotations

import os
import uuid
from collections.abc import Iterator
from pathlib import Path

import pytest
from sqlalchemy import create_engine, inspect
from sqlalchemy.orm import sessionmaker

from diagbase import models as m
from diagbase import webhooks as wh
from diagbase.pipeline.states import transition

ROOT = Path(__file__).resolve().parents[2]
TABLES = {"webhooks", "webhook_envois"}


def _alembic(url: str, action: str, revision: str) -> None:
    from alembic import command
    from alembic.config import Config

    cfg = Config(str(ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(ROOT / "alembic"))
    cfg.attributes["url"] = url
    cfg.attributes["configure_logger"] = False
    getattr(command, action)(cfg, revision)


def test_une_seule_tete() -> None:
    from alembic.config import Config
    from alembic.script import ScriptDirectory

    cfg = Config(str(ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(ROOT / "alembic"))
    tetes = ScriptDirectory.from_config(cfg).get_heads()
    assert len(tetes) == 1


def _aller_retour(url: str) -> None:
    _alembic(url, "upgrade", "head")
    eng = create_engine(url)
    try:
        assert set(inspect(eng).get_table_names()) >= TABLES
        colonnes = {c["name"] for c in inspect(eng).get_columns("webhook_envois")}
        modele = {c.name for c in m.EnvoiWebhook.__table__.columns}
        assert colonnes == modele
        _alembic(url, "downgrade", "0020")
        assert not TABLES & set(inspect(eng).get_table_names())
        _alembic(url, "upgrade", "head")
        assert set(inspect(eng).get_table_names()) >= TABLES
    finally:
        eng.dispose()


def test_migration_reversible_sqlite(tmp_path: Path) -> None:
    _aller_retour(f"sqlite:///{tmp_path / 'mig.db'}")


@pytest.fixture
def base_pg() -> Iterator[str]:
    admin_url = os.environ.get("DIAGBASE_TEST_PG_URL")
    if not admin_url:
        pytest.skip("DIAGBASE_TEST_PG_URL non définie")
    name = f"diagbase_wh_{uuid.uuid4().hex[:8]}"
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
def test_postgres_migration_file_et_envoi(base_pg: str, monkeypatch: pytest.MonkeyPatch) -> None:
    _aller_retour(base_pg)
    eng = create_engine(base_pg)
    requetes: list[bytes] = []

    def transport(url: str, corps: bytes, entetes: dict[str, str], timeout: float) -> int:
        requetes.append(corps)
        return 200

    monkeypatch.setattr(wh, "transport", transport)
    monkeypatch.setattr(wh, "resoudre", lambda hote: ["203.0.114.10"])
    try:
        sf = sessionmaker(eng, expire_on_commit=False)
        with sf() as session:
            session.add(
                m.Webhook(
                    url="https://recepteur.exemple.test/x",
                    secret="secret-de-test-0123456789",
                    evenements=["rapport.verse"],
                    cree_par="admin",
                )
            )
            r = m.Rapport(
                fichier_source="a.pdf",
                chemin_stockage="var/a.pdf",
                empreinte_sha256="a" * 64,
                depose_par="relecteur",
                statut=m.Statut.VALIDATED.value,
            )
            session.add(r)
            session.flush()
            transition(session, r, m.Statut.COMMITTED, "worker")
            session.commit()
        assert wh.envoyer_en_attente(sf) == 1 and len(requetes) == 1
        with sf() as session:
            [envoi] = session.query(m.EnvoiWebhook).all()
            assert envoi.statut == wh.ENVOYE
    finally:
        eng.dispose()
