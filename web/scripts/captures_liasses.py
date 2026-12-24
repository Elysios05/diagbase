"""Screenshots for issue #114 (390x844 and 1280x800): deposit of a bundle (« liasse ») split
into several reports, and the detail of a report that comes from a bundle.

Needs a running server with the build, a demo base (``diagbase demo``: it deposits bundles too)
and two bundle PDFs not yet deposited (one per screen size: without a worker, the same file
sent twice is refused as « en cours de traitement »), for instance generated with
``diagbase.domaines.immobilier.demo.generator.generate(out, n=4, seed=7, n_liasses=4)``.
Usage: python web/scripts/captures_liasses.py a.pdf b.pdf [base_url] [out_dir] [chrome_path]
"""

from __future__ import annotations

import sys
from pathlib import Path

from playwright.sync_api import Page, sync_playwright

LIASSES = [Path(sys.argv[1]), Path(sys.argv[2])]
BASE = sys.argv[3] if len(sys.argv) > 3 else "http://localhost:8765"
OUT = Path(sys.argv[4] if len(sys.argv) > 4 else "docs/captures/react")
CHROME = sys.argv[5] if len(sys.argv) > 5 else None
SIZES = {"mobile": (390, 844), "bureau": (1280, 800)}


def login(page: Page, who: str) -> None:
    page.goto(f"{BASE}/app/connexion")
    page.get_by_label("Identifiant").fill(who)
    page.get_by_label("Mot de passe").fill(who)
    page.get_by_role("button", name="Se connecter").click()
    page.get_by_role("button", name="Se déconnecter").wait_for()


OUT.mkdir(parents=True, exist_ok=True)
with sync_playwright() as p:
    browser = p.chromium.launch(executable_path=CHROME)
    for (name, (width, height)), liasse in zip(SIZES.items(), LIASSES, strict=True):
        page = browser.new_page(viewport={"width": width, "height": height})
        login(page, "relecteur")
        page.goto(f"{BASE}/app/depot")
        page.get_by_role("heading", name="Déposer des rapports").wait_for()
        page.get_by_label("Choisir des fichiers").set_input_files(liasse)
        page.get_by_role("button", name="Déposer le fichier").click()
        page.get_by_role("link", name="Suivre la file").wait_for()
        page.screenshot(path=OUT / f"depot-liasse-{name}.png", full_page=True)

        # Detail of the second report of the bundle.
        links = page.locator(".liasse-rapports a")
        second_report = int((links.nth(1).text_content() or "").split("n° ")[1])
        page.goto(f"{BASE}/app/rapports/{second_report}")
        page.get_by_text("Extrait de la liasse").wait_for()
        page.wait_for_load_state("networkidle")
        page.screenshot(path=OUT / f"rapport-liasse-{name}.png")
        page.close()
    browser.close()
