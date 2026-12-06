"""Screenshots of the dashboard (390x844 and 1280x800) for pull requests.

Needs a running server with the build (see captures.py). The demo base has no score drift
and an empty queue once the demo is processed: for meaningful pictures, add synthetic
reports waiting in the queue and a score history with a drop before running this script.
Usage: python web/scripts/captures_tableau.py [base_url] [out_dir] [chrome_path]
"""

from __future__ import annotations

import sys
from pathlib import Path

from playwright.sync_api import Page, sync_playwright

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://localhost:8765"
OUT = Path(sys.argv[2] if len(sys.argv) > 2 else "docs/captures/react")
CHROME = sys.argv[3] if len(sys.argv) > 3 else None
SIZES = {"mobile": (390, 844), "bureau": (1280, 800)}


def login(page: Page, who: str) -> None:
    page.goto(f"{BASE}/app/connexion")
    page.get_by_label("Identifiant").fill(who)
    page.get_by_label("Mot de passe").fill(who)
    page.get_by_role("button", name="Se connecter").click()
    page.get_by_role("heading", name="Suivi des rapports").wait_for()


OUT.mkdir(parents=True, exist_ok=True)
with sync_playwright() as p:
    browser = p.chromium.launch(executable_path=CHROME)
    for name, (width, height) in SIZES.items():
        context = browser.new_context(viewport={"width": width, "height": height})
        page = context.new_page()
        login(page, "lecteur")
        page.get_by_role("link", name="Tableau de bord").click()
        page.get_by_role("heading", name="Progression de la pipeline").wait_for()
        page.get_by_text("Serveur et base").wait_for()
        page.wait_for_timeout(500)
        page.screenshot(path=OUT / f"tableau-{name}.png")
        page.screenshot(path=OUT / f"tableau-complet-{name}.png", full_page=True)
        context.close()

        context = browser.new_context(viewport={"width": width, "height": height})
        page = context.new_page()
        login(page, "admin")
        page.goto(f"{BASE}/app/tableau-de-bord")
        page.get_by_label("Extractions lancées par minute au plus (0 = sans plafond)").fill("30")
        page.get_by_role("button", name="Enregistrer le plafond").click()
        page.get_by_text("Plafond enregistré").wait_for()
        page.get_by_role("button", name="Lancer l'auto-test").click()
        page.locator(".controles li").first.wait_for()
        page.wait_for_timeout(500)
        page.screenshot(path=OUT / f"tableau-admin-{name}.png", full_page=True)
        # Put the cap back for the next size.
        page.get_by_label("Extractions lancées par minute au plus (0 = sans plafond)").fill("0")
        page.get_by_role("button", name="Enregistrer le plafond").click()
        page.get_by_text("Plafond retiré").wait_for()
        context.close()
    browser.close()
