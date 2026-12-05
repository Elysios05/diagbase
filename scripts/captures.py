"""Regenerate the README / user-guide screenshots into docs/captures/.

Builds a temporary demo base (synthetic PDFs, mock AI), takes one real review decision so the
learning loop is visible, starts the web server and captures each screen with Playwright.

Usage : python scripts/captures.py [--n 200]
"""

from __future__ import annotations

import argparse
import os
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "docs" / "captures"
# Chromium installed by « playwright install » is used by default; set
# PLAYWRIGHT_CHROMIUM_EXECUTABLE to use another binary (e.g. a pre-installed one).
LOCAL_CHROMIUM = Path(
    os.environ.get(
        "PLAYWRIGHT_CHROMIUM_EXECUTABLE", "/opt/pw-browsers/chromium-1243/chrome-linux64/chrome"
    )
)


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def prepare(work: Path, n: int) -> dict[str, str]:
    env = dict(
        os.environ,
        DIAGBASE_DATABASE_URL=f"sqlite:///{work / 'captures.db'}",
        DIAGBASE_DATA_DIR=str(work / "var"),
        DIAGBASE_INBOX_DIR=str(work / "var" / "inbox"),
        DIAGBASE_REFERENCE_DIR=str(work / "var" / "reference"),
        DIAGBASE_AI_PROVIDER="mock",
    )
    script = (
        "from diagbase.bootstrap import migrate\n"
        "from diagbase.config import get_settings\n"
        "migrate(get_settings().database_url)\n"
        "from diagbase.demo_seed import seed_demo\n"
        f"print(seed_demo(n={n}))\n"
        # One real decision: the cabinet that misspells its own name -> alias + propagation.
        "from sqlalchemy import select\n"
        "from diagbase import models as m\n"
        "from diagbase.db import session_factory\n"
        "from diagbase.review import service as rv\n"
        "s = get_settings(); sf = session_factory()\n"
        "with sf() as db:\n"
        "    t = rv.triage(db)\n"
        "g = next(g for g in t['groupes'] if g['champ'] == 'diagnostiqueur.raison_sociale')\n"
        "rid = g['rapports'][0]\n"
        "with sf() as db:\n"
        "    rv.acquire_lock(db, rid, 'relecteur', s)\n"
        "d = rv.Decision(g['champ'], rv.Choix.REFERENCE_ALIAS,\n"
        "                g['valeur_ia'], g['valeur_reference'])\n"
        "print(rv.apply_decisions(sf, rid, 'relecteur', [d], s).message)\n"
        "from diagbase.pipeline.workers import run_until_idle\n"
        "run_until_idle(sf, s)\n"
    )
    subprocess.run([sys.executable, "-c", script], env=env, cwd=ROOT, check=True)
    return env


def capture(env: dict[str, str]) -> None:
    from playwright.sync_api import sync_playwright

    port = free_port()
    proc = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "diagbase.main:app", "--port", str(port)],
        env=env,
        cwd=ROOT,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    base = f"http://127.0.0.1:{port}"
    try:
        for _ in range(100):
            try:
                if httpx.get(base + "/api/health", timeout=1).status_code == 200:
                    break
            except httpx.HTTPError:
                time.sleep(0.2)
        OUT.mkdir(parents=True, exist_ok=True)
        with sync_playwright() as p:
            kwargs = {"executable_path": str(LOCAL_CHROMIUM)} if LOCAL_CHROMIUM.exists() else {}
            browser = p.chromium.launch(**kwargs)
            page = browser.new_page(viewport={"width": 1400, "height": 900})
            page.emulate_media(reduced_motion="reduce")

            def login(who: str) -> None:
                page.goto(base + "/connexion")
                page.fill("input[name=login]", who)
                page.fill("input[name=mot_de_passe]", who)
                page.click("form[action='/connexion'] button")
                page.wait_for_selector(".flash-info")

            def shot(name: str, url: str, wait: str, full: bool = False) -> None:
                page.goto(base + url)
                page.wait_for_selector(wait)
                page.wait_for_load_state("networkidle")
                page.screenshot(path=str(OUT / f"{name}.png"), full_page=full)
                print("capture", name)

            login("relecteur")
            shot("tableau-de-bord", "/", ".kpis")
            shot("suivi", "/suivi", "table.data")
            shot("revue-file", "/revue", "text=Causes les plus fréquentes")
            # A report with a disagreement to arbitrate (not the first of the queue).
            page.goto(base + "/revue")
            href = page.locator("tr:has-text('désaccord à arbitrer') a").first.get_attribute("href")
            shot("revue", str(href), "fieldset.desaccord")
            page.goto(base + "/recherche")
            page.fill("#question", "Quels DPE sont classés F ou G ?")
            page.click("text=Poser la question")
            page.wait_for_selector("table.results")
            page.screenshot(path=str(OUT / "recherche.png"), full_page=True)
            print("capture recherche")
            login("admin")
            shot("administration", "/admin", "#alias")
            browser.close()
    finally:
        proc.terminate()
        proc.wait(timeout=10)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--n", type=int, default=200)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        capture(prepare(Path(tmp), args.n))


if __name__ == "__main__":
    main()
