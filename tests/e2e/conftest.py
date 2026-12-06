"""Shared fixtures of the end-to-end tests: synthetic demo set, live server, browser."""

from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
import time
from collections.abc import Iterator
from pathlib import Path

import httpx
import pytest

ROOT = Path(__file__).resolve().parents[2]
SHOTS = ROOT / "test-results"
LOCAL_CHROMIUM = Path("/opt/pw-browsers/chromium-1243/chrome-linux64/chrome")


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


@pytest.fixture(scope="module")
def demo(tmp_path_factory: pytest.TempPathFactory) -> tuple[Path, list[dict]]:
    from diagbase.demo.generator import generate

    out = tmp_path_factory.mktemp("demo")
    generate(out, n=100, seed=42)
    return out, json.loads((out / "verite_terrain.json").read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def var_dir(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """Data directory of the live server (database file included)."""
    return tmp_path_factory.mktemp("var")


@pytest.fixture(scope="module")
def server(demo, var_dir: Path) -> Iterator[str]:
    out, _ = demo
    var = var_dir
    env = dict(
        os.environ,
        DIAGBASE_DATABASE_URL=f"sqlite:///{var / 'e2e.db'}",
        DIAGBASE_DATA_DIR=str(var),
        DIAGBASE_INBOX_DIR=str(var / "inbox"),
        DIAGBASE_REFERENCE_DIR=str(out / "reference"),
        DIAGBASE_AI_PROVIDER="mock",
        DIAGBASE_EMBEDDED_WORKER="true",
        DIAGBASE_WORKER_POLL_S="0.5",
    )
    subprocess.run([sys.executable, "-m", "diagbase.cli", "init"], env=env, check=True, cwd=ROOT)
    port = _free_port()
    proc = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "diagbase.main:app", "--port", str(port)],
        env=env,
        cwd=ROOT,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
    )
    base = f"http://127.0.0.1:{port}"
    for _ in range(100):
        try:
            if httpx.get(base + "/api/health", timeout=1).status_code == 200:
                break
        except httpx.HTTPError:
            time.sleep(0.2)
    else:  # pragma: no cover
        proc.kill()
        raise RuntimeError("le serveur n'a pas démarré")
    yield base
    proc.terminate()
    proc.wait(timeout=10)


@pytest.fixture(scope="module")
def browser():
    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        # CI installs Playwright's own Chromium; offline machines can point to a system Chrome.
        override = os.environ.get("DIAGBASE_E2E_CHROME")
        local = override or (str(LOCAL_CHROMIUM) if LOCAL_CHROMIUM.exists() else None)
        kwargs = {"executable_path": local} if local else {}
        b = p.chromium.launch(**kwargs)
        yield b
        b.close()


def shot(page, name: str) -> None:
    SHOTS.mkdir(exist_ok=True)
    page.screenshot(path=str(SHOTS / f"e2e-{name}.png"), full_page=True)
