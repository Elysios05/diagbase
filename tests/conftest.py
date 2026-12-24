from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine
from sqlalchemy.orm import Session

from diagbase import security
from diagbase.config import Settings, get_settings
from diagbase.db import make_engine, session_factory, set_engine

security.ITERATIONS = 1000  # fast hashing in tests


@pytest.fixture
def settings(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Settings]:
    monkeypatch.setenv("DIAGBASE_DATA_DIR", str(tmp_path / "var"))
    monkeypatch.setenv("DIAGBASE_INBOX_DIR", str(tmp_path / "var" / "inbox"))
    monkeypatch.setenv("DIAGBASE_DATABASE_URL", f"sqlite:///{tmp_path / 'test.db'}")
    monkeypatch.setenv("DIAGBASE_READONLY_DATABASE_URL", "")
    monkeypatch.setenv("DIAGBASE_AI_PROVIDER", "mock")
    monkeypatch.setenv("DIAGBASE_REFERENCE_DIR", str(tmp_path / "reference"))
    get_settings.cache_clear()
    s = get_settings()
    s.storage_dir.mkdir(parents=True, exist_ok=True)
    yield s
    get_settings.cache_clear()


@pytest.fixture
def engine(settings: Settings) -> Iterator[Engine]:
    from diagbase.bootstrap import create_schema, ensure_demo_users, sync_referentiel

    eng = make_engine(settings.database_url)
    create_schema(eng)
    set_engine(eng)
    with session_factory()() as s:
        sync_referentiel(s)
        ensure_demo_users(s)
        s.commit()
    yield eng
    eng.dispose()


@pytest.fixture
def session(engine: Engine) -> Iterator[Session]:
    s = session_factory()()
    try:
        yield s
    finally:
        s.close()


@pytest.fixture
def client(engine: Engine) -> Iterator[TestClient]:
    from diagbase.limiteur import connexions
    from diagbase.main import create_app

    connexions.__init__()  # type: ignore[misc]  # no failed login left by another test
    with TestClient(create_app()) as c:
        yield c


from tests.test_nlsql_executor import donnees  # noqa: E402, F401  (shared fixture)
