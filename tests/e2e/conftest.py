"""Shared fixtures of the end-to-end tests: synthetic demo set, live server, browser."""

from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
import time
from collections.abc import Callable, Iterator
from pathlib import Path

import httpx
import pytest
from playwright.sync_api import BrowserContext, Page

ROOT = Path(__file__).resolve().parents[2]
SHOTS = ROOT / "test-results"
LOCAL_CHROMIUM = Path("/opt/pw-browsers/chromium-1243/chrome-linux64/chrome")


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


@pytest.fixture(scope="module")
def demo(tmp_path_factory: pytest.TempPathFactory) -> tuple[Path, list[dict]]:
    from diagbase.domaines.immobilier.demo.generator import generate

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


@pytest.hookimpl(tryfirst=True, hookwrapper=True)
def pytest_runtest_makereport(item, call):
    """Keep each phase's report on the test item, so fixtures can tell if the test failed."""
    outcome = yield
    setattr(item, f"rep_{call.when}", outcome.get_result())


@pytest.fixture
def new_page(browser, request: pytest.FixtureRequest) -> Iterator[Callable[..., Page]]:
    """Factory of pages that record a Playwright trace; the trace is kept only if the test fails.

    Open the saved file with ``playwright show-trace test-results/trace-<test>-<n>.zip``.
    """
    contexts: list[BrowserContext] = []

    def make(width: int = 1280, height: int = 800, **kwargs) -> Page:
        context = browser.new_context(viewport={"width": width, "height": height}, **kwargs)
        context.tracing.start(screenshots=True, snapshots=True, sources=True)
        context.set_default_timeout(15_000)
        contexts.append(context)
        return context.new_page()

    yield make
    failed = getattr(request.node, "rep_call", None) is not None and request.node.rep_call.failed
    for n, context in enumerate(contexts, start=1):
        if failed:
            SHOTS.mkdir(exist_ok=True)
            context.tracing.stop(path=str(SHOTS / f"trace-{request.node.name}-{n}.zip"))
        else:
            context.tracing.stop()
        context.close()


_CONFIRM_SCRIPT = """
window.confirm = (message) => {
  const log = JSON.parse(sessionStorage.getItem("e2e-confirms") ?? "[]");
  log.push(String(message));
  sessionStorage.setItem("e2e-confirms", JSON.stringify(log));
  return true;
};
"""


def auto_confirm(page: Page) -> Callable[[], list[str]]:
    """Answer "OK" to every ``window.confirm`` and return a reader of the questions asked.

    Native dialogs handled through Playwright's ``dialog`` event sometimes arrive already closed
    ("No dialog is showing"), which silently cancels the action (issue #97). Replacing
    ``confirm`` in the page is deterministic; the log lives in ``sessionStorage`` so that it
    survives page loads.
    """
    page.add_init_script(_CONFIRM_SCRIPT)

    def asked() -> list[str]:
        return page.evaluate("JSON.parse(sessionStorage.getItem('e2e-confirms') ?? '[]')")

    return asked


def shot(page, name: str) -> None:
    SHOTS.mkdir(exist_ok=True)
    page.screenshot(path=str(SHOTS / f"e2e-{name}.png"), full_page=True)
