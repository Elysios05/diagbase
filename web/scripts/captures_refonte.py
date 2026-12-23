"""Screenshots of the visual redesign (issues #226, #231), 390x844 and 1280x800, light and dark.

Home page of the four domains, and the page of an invoice in review. The script stops if a
home page is wider than the screen or if a pill of the priorities is cut (#231).
Needs a running server with the build (`npm run build`, then `uvicorn diagbase.main:app
--port 8765`) on a demo base holding every domain (`diagbase demo --domaine tous --n 80`,
then `etaler_demo.py` so that the activity curves have more than one day).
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
DOMAINES = {
    "factures": "factures",
    "immobilier": "immobilier",
    "baux": "baux",
    "controle_technique": "controle-technique",
}
# True when nothing sticks out: neither the page, nor a pill out of the priorities card.
RIEN_NE_DEPASSE = """() => {
  const carte = document.querySelector('.bloc-priorites').getBoundingClientRect();
  const pastilles = [...document.querySelectorAll('.table-accueil .badge')];
  return document.documentElement.scrollWidth <= window.innerWidth
    && pastilles.every((p) => p.getBoundingClientRect().right <= carte.right);
}"""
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
    if not page.evaluate(RIEN_NE_DEPASSE):
        sys.exit(f"{nom} : un élément dépasse à droite")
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
            for domaine, nom in DOMAINES.items():
                accueil(page, domaine, f"refonte-accueil-{nom}-{taille}-{theme}")
            page.locator(".selecteur-domaine select").select_option("factures")
            page.goto(f"{BASE}/app/rapports/{FACTURE}")
            page.get_by_role("heading", name="Ce qui a été lu dans le document").wait_for()
            page.screenshot(path=OUT / f"refonte-fiche-{taille}-{theme}.png")
            context.close()
    browser.close()
