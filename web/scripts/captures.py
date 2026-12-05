"""Screenshots of the React screens (390x844 and 1280x800) for pull requests.

Needs a running server with the build: `npm run build` then
`uvicorn diagbase.main:app --port 8765`, and a demo base (`diagbase demo --n 30`).
Usage: python web/scripts/captures.py [base_url] [out_dir] [chrome_path]
"""

from __future__ import annotations

import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://localhost:8765"
OUT = Path(sys.argv[2] if len(sys.argv) > 2 else "docs/captures/react")
CHROME = sys.argv[3] if len(sys.argv) > 3 else None
SIZES = {"mobile": (390, 844), "bureau": (1280, 800)}

OUT.mkdir(parents=True, exist_ok=True)
with sync_playwright() as p:
    browser = p.chromium.launch(executable_path=CHROME)
    for name, (width, height) in SIZES.items():
        page = browser.new_page(viewport={"width": width, "height": height})
        page.goto(f"{BASE}/app/connexion")
        page.get_by_role("heading", name="Se connecter").wait_for()
        page.screenshot(path=OUT / f"connexion-{name}.png")

        page.get_by_label("Identifiant").fill("lecteur")
        page.get_by_label("Mot de passe").fill("mauvais")
        page.get_by_role("button", name="Se connecter").click()
        page.get_by_role("alert").wait_for()
        page.screenshot(path=OUT / f"connexion-erreur-{name}.png")

        page.get_by_label("Mot de passe").fill("relecteur")
        page.get_by_label("Identifiant").fill("relecteur")
        page.get_by_role("button", name="Se connecter").click()
        page.get_by_role("heading", name="Suivi des rapports").wait_for()
        page.locator("table.data tbody tr").first.wait_for()
        page.screenshot(path=OUT / f"suivi-{name}.png")

        page.get_by_role("button", name="À revoir").click()
        page.wait_for_url("**statut=REVIEW_REQUIRED")
        page.wait_for_timeout(300)
        page.screenshot(path=OUT / f"suivi-filtre-{name}.png")
        page.close()
    browser.close()
print(f"captures écrites dans {OUT}")
