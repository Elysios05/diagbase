"""End-to-end browser test (Playwright): deposit → extraction → review with alias →
propagation → question in French → export. Run with ``pytest -m e2e tests/e2e``."""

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

pytestmark = pytest.mark.e2e
ROOT = Path(__file__).resolve().parents[2]
SHOTS = ROOT / "test-results"
# Chromium installed by « playwright install » is used by default; set
# PLAYWRIGHT_CHROMIUM_EXECUTABLE to use another binary (e.g. a pre-installed one).
LOCAL_CHROMIUM = Path(
    os.environ.get(
        "PLAYWRIGHT_CHROMIUM_EXECUTABLE", "/opt/pw-browsers/chromium-1243/chrome-linux64/chrome"
    )
)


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
def server(demo, tmp_path_factory: pytest.TempPathFactory) -> Iterator[str]:
    out, _ = demo
    var = tmp_path_factory.mktemp("var")
    env = dict(
        os.environ,
        DIAGBASE_DATABASE_URL=f"sqlite:///{var / 'e2e.db'}",
        DIAGBASE_DATA_DIR=str(var),
        DIAGBASE_INBOX_DIR=str(var / "inbox"),
        DIAGBASE_REFERENCE_DIR=str(out / "reference"),
        DIAGBASE_AI_PROVIDER="mock",
        DIAGBASE_EMBEDDED_WORKER="true",
        DIAGBASE_DEMO_ACCOUNTS="true",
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
        kwargs = {"executable_path": str(LOCAL_CHROMIUM)} if LOCAL_CHROMIUM.exists() else {}
        b = p.chromium.launch(**kwargs)
        yield b
        b.close()


def shot(page, name: str) -> None:
    SHOTS.mkdir(exist_ok=True)
    page.screenshot(path=str(SHOTS / f"e2e-{name}.png"), full_page=True)


def test_parcours_complet(server, browser, demo) -> None:
    out, verite = demo
    # Three text reports of the cabinet that always misspells its own name, and nothing else wrong.
    choisis = [
        e
        for e in verite
        if not e["scanne"]
        and e["erreurs"] == ["alias_raison_sociale"]
        and not e["fautes_reference"]
    ][:3]
    assert len(choisis) == 3
    page = browser.new_page(viewport={"width": 1400, "height": 900}, accept_downloads=True)

    # Login as reviewer.
    page.goto(server + "/connexion")
    page.fill("input[name=login]", "relecteur")
    page.fill("input[name=mot_de_passe]", "relecteur")
    page.click("form[action='/connexion'] button")
    page.wait_for_selector("text=Bienvenue")

    # 1. Deposit through the UI.
    page.goto(server + "/depot")
    page.set_input_files("input[name=fichiers]", [str(out / "pdf" / e["fichier"]) for e in choisis])
    page.click("text=Déposer les fichiers")
    page.wait_for_selector("text=Résultat du dépôt")
    assert page.locator(".res-cree").count() == 3
    shot(page, "1-depot")

    # 2. Extraction by the background worker: the three reports end up in review.
    deadline = time.time() + 120
    while time.time() < deadline:
        page.goto(server + "/suivi?statut=REVIEW_REQUIRED")
        if (
            page.locator("table.data tbody tr a[href^='/rapports/']").count() >= 6
        ):  # 3 rows × 2 links
            break
        time.sleep(1)
    else:
        pytest.fail("les rapports ne sont pas arrivés en revue")
    shot(page, "2-suivi")

    # 3. Review: keep the reference and memorise the variant.
    page.goto(server + "/revue")
    assert page.locator("text=Causes les plus fréquentes").is_visible()
    page.click("text=Commencer la revue")
    page.wait_for_selector("fieldset.desaccord")
    assert "Diag. Hirondelle" in page.locator("fieldset.desaccord").first.inner_text()
    for fs in page.locator("fieldset.desaccord").all():
        fs.locator("input[value=reference_alias]").check()
    shot(page, "3-revue")
    page.click("text=Enregistrer et passer au suivant")

    # 4. Propagation: the two other reports are fixed by the alias.
    flash = page.locator(".flash-info").first
    flash.wait_for()
    assert "2 autre(s) rapport(s) corrigé(s)" in flash.inner_text()
    shot(page, "4-propagation")
    deadline = time.time() + 60
    while time.time() < deadline:
        page.goto(server + "/suivi?statut=COMMITTED")
        if page.locator("table.data tbody tr a[href^='/rapports/']").count() >= 6:
            break
        time.sleep(1)
    else:
        pytest.fail("les rapports n'ont pas été versés après propagation")

    # 5. Question in French.
    e0 = choisis[0]["canonique"]
    ville = e0["bien"]["ville"]
    question = f"Diagnostics à {ville}"
    page.goto(server + "/recherche")
    page.fill("#question", question)
    page.click("text=Poser la question")
    page.wait_for_selector(".answer")
    assert ville in page.locator(".answer").inner_text()
    assert page.locator("table.results tbody tr").count() >= 1
    shot(page, "5-question")

    # 6. Export.
    with page.expect_download() as dl:
        page.click("text=Exporter en CSV")
    content = Path(dl.value.path()).read_text(encoding="utf-8-sig")
    assert content.startswith("# question : ") and "Diagnostics Hirondelle" in content
    with page.expect_download() as dl2:
        page.click("text=Exporter en Excel")
    assert dl2.value.suggested_filename.endswith(".xlsx")
    page.close()
