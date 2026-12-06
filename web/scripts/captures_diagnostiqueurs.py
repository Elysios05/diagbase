"""Screenshots of the duplicate diagnosticians screen and the header counter (390x844 and
1280x800) for pull requests.

Needs a running server with the build (`npm run build`, then
`uvicorn diagbase.main:app --port 8765`) on a fresh demo base (`diagbase init` then
`diagbase demo --n 80`: it contains look-alike diagnosticians). For each size: the groups, the
preview of the first group, the result of the confirmed merge with its history entry.
Usage: python web/scripts/captures_diagnostiqueurs.py base_url out_dir [chrome_path]
"""

from __future__ import annotations

import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

BASE = sys.argv[1]
OUT = Path(sys.argv[2])
CHROME = sys.argv[3] if len(sys.argv) > 3 else None
SIZES = {"mobile": (390, 844), "bureau": (1280, 800)}

OUT.mkdir(parents=True, exist_ok=True)
with sync_playwright() as p:
    browser = p.chromium.launch(executable_path=CHROME)
    for name, (width, height) in SIZES.items():
        page = browser.new_page(viewport={"width": width, "height": height})
        page.goto(f"{BASE}/app/connexion")
        page.get_by_label("Identifiant").fill("admin")
        page.get_by_label("Mot de passe").fill("admin")
        page.get_by_role("button", name="Se connecter").click()
        page.locator(".compteur-revue").wait_for()
        page.screenshot(path=OUT / f"compteur-revue-{name}.png")

        page.get_by_role("link", name="Administration").click()
        section = page.get_by_role("region", name="Diagnostiqueurs en double probable")
        section.get_by_role("button", name="Voir l'aperçu").first.wait_for()
        section.scroll_into_view_if_needed()
        page.screenshot(path=OUT / f"diagnostiqueurs-groupes-{name}.png")

        groupe = section.locator(".dupgroup").first
        groupe.get_by_role("button", name="Voir l'aperçu").click()
        apercu = groupe.get_by_label("Aperçu de la fusion")
        apercu.wait_for()
        apercu.scroll_into_view_if_needed()
        page.screenshot(path=OUT / f"diagnostiqueurs-apercu-{name}.png")

        page.once("dialog", lambda dialog: dialog.accept())
        apercu.get_by_role("button", name="Confirmer la fusion").click()
        section.get_by_text("Fusion faite").wait_for()
        historique = page.locator(".historique-fusions")
        historique.get_by_role("button", name="Annuler la fusion").first.wait_for()
        historique.scroll_into_view_if_needed()
        page.screenshot(path=OUT / f"diagnostiqueurs-historique-{name}.png")

        # Undo from the history: the group comes back (the next size starts from a clean state).
        page.once("dialog", lambda dialog: dialog.accept())
        historique.get_by_role("button", name="Annuler la fusion").first.click()
        historique.get_by_text("Fusion annulée").wait_for()
        page.close()
    browser.close()
