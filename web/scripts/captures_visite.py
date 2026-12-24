"""Screenshots for issue #27, guided tour (390x844 and 1280x800), for pull requests.

Needs a running server with the build (see captures.py) and the demo accounts. The browser
reports itself as automated, which keeps the tour closed by itself, so the script hides that
flag to show the automatic opening of the first visit, then starts it by hand from "Mon compte".
Usage: python web/scripts/captures_visite.py [base_url] [out_dir] [chrome_path]
"""

from __future__ import annotations

import sys
from pathlib import Path

from playwright.sync_api import Page, sync_playwright

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://localhost:8765"
OUT = Path(sys.argv[2] if len(sys.argv) > 2 else "docs/captures/react")
CHROME = sys.argv[3] if len(sys.argv) > 3 else None
SIZES = {"mobile": (390, 844), "bureau": (1280, 800)}
HIDE_WEBDRIVER = "Object.defineProperty(navigator, 'webdriver', {get: () => false})"


def login(page: Page, who: str) -> None:
    page.goto(f"{BASE}/app/connexion")
    page.get_by_label("Identifiant").fill(who)
    page.get_by_label("Mot de passe").fill(who)
    page.get_by_role("button", name="Se connecter").click()


OUT.mkdir(parents=True, exist_ok=True)
with sync_playwright() as p:
    browser = p.chromium.launch(executable_path=CHROME)
    for name, (width, height) in SIZES.items():
        context = browser.new_context(viewport={"width": width, "height": height})
        context.add_init_script(HIDE_WEBDRIVER)
        page = context.new_page()
        login(page, "admin")
        dialog = page.get_by_role("dialog")
        dialog.wait_for()
        page.wait_for_load_state("networkidle")
        page.screenshot(path=OUT / f"visite-accueil-{name}.png")
        steps = ("Revue", "Administration")
        while dialog.get_by_role("button", name="Suivant").count():
            dialog.get_by_role("button", name="Suivant").click()
            title = dialog.get_by_role("heading").inner_text()
            if title in steps:
                page.screenshot(path=OUT / f"visite-{title.lower()}-{name}.png")
        dialog.get_by_role("button", name="Terminer").click()

        page.goto(f"{BASE}/app/compte")
        page.get_by_role("heading", name="Visite guidée").wait_for()
        page.screenshot(path=OUT / f"visite-compte-{name}.png", full_page=True)
        context.close()
    browser.close()
