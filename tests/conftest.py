from __future__ import annotations

from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient


@pytest.fixture
def client() -> Iterator[TestClient]:
    from diagbase.main import create_app

    with TestClient(create_app()) as c:
        yield c
