"""Screenshots of issue #225 (390x844 and 1280x800, light and dark): two readings that differ.

- `revue`: the scan prepared by preparer_deux_lectures.py (second reading altered);
- `vide`: a real disagreement of the demo, the second reading found nothing;
- `liste`: a real disagreement in a list row;
- `fiche`: the detail page of the first report, read-only.
The script stops if a screen is wider than the window. Needs a running server with the build
on a demo base made with `DIAGBASE_DOUBLE_LECTURE=true` (see preparer_deux_lectures.py).
Usage: python web/scripts/captures_deux_lectures.py base_url out_dir id_revue id_vide id_liste
"""

from __future__ import annotations

import sys
from pathlib import Path

from playwright.sync_api import Page, sync_playwright

BASE, OUT = sys.argv[1], Path(sys.argv[2])
REVUE, VIDE, LISTE = sys.argv[3:6]
CHROME = sys.argv[6] if len(sys.argv) > 6 else None
SIZES = {"mobile": (390, 844), "bureau": (1280, 800)}
THEMES = {"clair": "light", "sombre": "dark"}

# Scrolls a title to the top, below the header (sticky on a large screen).
EN_HAUT = """e => {
  const entete = window.innerWidth > 700 ? 130 : 12;
  window.scrollBy(0, e.getBoundingClientRect().top - entete);
}"""


def capture(page: Page, nom: str) -> None:
    page.wait_for_load_state("networkidle")
    page.wait_for_timeout(300)
    if not page.evaluate("document.documentElement.scrollWidth <= window.innerWidth"):
        sys.exit(f"{nom} : un élément dépasse à droite")
    page.screenshot(path=OUT / f"deux-lectures-{nom}.png")


def ouvrir(page: Page, chemin: str) -> None:
    page.goto(f"{BASE}/app/{chemin}")
    page.get_by_role("heading", name="Deux lectures en désaccord").wait_for()
    page.locator(".page-image img").wait_for()


with sync_playwright() as p:
    browser = p.chromium.launch(executable_path=CHROME)
    for taille, (width, height) in SIZES.items():
        for theme, schema in THEMES.items():
            context = browser.new_context(
                viewport={"width": width, "height": height},
                color_scheme=schema,
                reduced_motion="reduce",
            )
            page = context.new_page()
            page.goto(f"{BASE}/app/connexion")
            page.get_by_label("Identifiant").fill("relecteur")
            page.get_by_label("Mot de passe").fill("relecteur")
            page.get_by_role("button", name="Se connecter").click()
            page.wait_for_url("**/tableau-de-bord")
            suffixe = f"{taille}-{theme}"
            titre = page.get_by_role("heading", name="Deux lectures en désaccord")

            ouvrir(page, f"revue/{REVUE}")
            page.locator(".zone-lecture-1").wait_for()
            titre.evaluate(EN_HAUT)
            capture(page, f"revue-{suffixe}")
            if taille == "mobile":  # the page is above the decisions: shown on its own
                page.get_by_role("button", name="Voir page").first.click()
                capture(page, f"page-{suffixe}")
            for nom, rid in (("vide", VIDE), ("liste", LISTE)):
                ouvrir(page, f"revue/{rid}")
                titre.evaluate(EN_HAUT)
                capture(page, f"{nom}-{suffixe}")
            ouvrir(page, f"rapports/{REVUE}")
            titre.evaluate(EN_HAUT)
            capture(page, f"fiche-{suffixe}")
            context.close()
    browser.close()
