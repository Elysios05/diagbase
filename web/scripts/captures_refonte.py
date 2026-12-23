"""Screenshots of the visual redesign (issue #226), 390x844 and 1280x800, light and dark.

Home page of the invoices, home page of real estate, and the page of an invoice in review.
Needs a running server with the build (`npm run build`, then `uvicorn diagbase.main:app
--port 8765`) on a demo base holding every domain (`diagbase demo --domaine tous --n 80`).
Animations are turned off (`reduced_motion`): the pictures show the final state.
Usage: python web/scripts/captures_refonte.py base_url out_dir facture_id [chrome_path]
"""

from __future__ import annotations

import sys
from pathlib import Path

from playwright.sync_api import Page, sync_playwright

BASE = sys.argv[1]
OUT = Path(sys.argv[2])
FACTURE = sys.argv[3]
CHROME = sys.argv[4] if len(sys.argv) > 4 else None
SIZES = {"mobile": (390, 844), "bureau": (1280, 800)}
THEMES = {"clair": "light", "sombre": "dark"}


def connecter(page: Page) -> None:
    page.goto(f"{BASE}/app/connexion")
    page.get_by_label("Identifiant").fill("relecteur")
    page.get_by_label("Mot de passe").fill("relecteur")
    page.get_by_role("button", name="Se connecter").click()
    page.wait_for_url("**/tableau-de-bord")


def accueil(page: Page, domaine: str, nom: str) -> None:
    page.locator(".selecteur-domaine select").select_option(domaine)
    page.goto(f"{BASE}/app/tableau-de-bord")
    page.get_by_role("heading", name="À traiter en priorité").wait_for()
    page.locator(".table-accueil").wait_for()
    page.screenshot(path=OUT / f"{nom}.png", full_page=True)


OUT.mkdir(parents=True, exist_ok=True)
with sync_playwright() as p:
    browser = p.chromium.launch(executable_path=CHROME)
    for taille, (width, height) in SIZES.items():
        for theme, schema in THEMES.items():
            context = browser.new_context(
                viewport={"width": width, "height": height},
                color_scheme=schema,  # the app follows the system theme by default
                reduced_motion="reduce",
            )
            page = context.new_page()
            connecter(page)
            accueil(page, "factures", f"refonte-accueil-factures-{taille}-{theme}")
            accueil(page, "immobilier", f"refonte-accueil-immobilier-{taille}-{theme}")
            page.locator(".selecteur-domaine select").select_option("factures")
            page.goto(f"{BASE}/app/rapports/{FACTURE}")
            page.get_by_role("heading", name="Ce qui a été lu dans le document").wait_for()
            page.screenshot(path=OUT / f"refonte-fiche-{taille}-{theme}.png")
            context.close()
    browser.close()
