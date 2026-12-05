"""Shared pytest fixtures (owned by the project lead)."""

import socket
from collections.abc import Iterator

import pytest


@pytest.fixture(autouse=True)
def _no_network(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Tests must never reach the network (AI is mocked)."""

    def guard(*_args: object, **_kwargs: object) -> None:
        raise RuntimeError("Network access is forbidden in tests")

    monkeypatch.setattr(socket.socket, "connect", guard)
    yield
