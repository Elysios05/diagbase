from __future__ import annotations

import pytest


def pytest_configure(config: pytest.Config) -> None:
    config.addinivalue_line(
        "markers", "charge: gros test de charge, lancé seulement si DIAGBASE_TEST_CHARGE est défini"
    )
