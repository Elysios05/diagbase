"""Screenshots of the merge history and its undo (390x844 and 1280x800) for pull requests.

Needs a running server with the build (`npm run build`, then
`uvicorn diagbase.main:app --port 8765`) on a fresh demo base (`diagbase init` then
`diagbase demo --n 80`: it contains probable duplicate properties). For each size the script
merges the first group, shows the history, undoes the merge (the group comes back). Then, on
the desktop size, it merges again, changes the kept property directly in the SQLite base
(as if someone had corrected it since) and shows the server's refusal.
Usage: python web/scripts/captures_fusions.py base_url out_dir sqlite_path [chrome_path]
"""

from __future__ import annotations

import sqlite3
import sys
from pathlib import Path

from playwright.sync_api import Page, sync_playwright

BASE = sys.argv[1]
OUT = Path(sys.argv[2])
DB = sys.argv[3]
CHROME = sys.argv[4] if len(sys.argv) > 4 else None
SIZES = {"mobile": (390, 844), "bureau": (1280, 800)}


def fusionner_premier_groupe(page: Page) -> None:
    doublons = page.get_by_role("region", name="Biens en double probable")
    groupe = doublons.locator(".dupgroup").first
    groupe.get_by_role("button", name="Voir l'aperçu").click()
    apercu = groupe.get_by_label("Aperçu de la fusion")
    apercu.wait_for()
    page.once("dialog", lambda dialog: dialog.accept())
    apercu.get_by_role("button", name="Confirmer la fusion").click()
    doublons.get_by_text("Fusion faite").wait_for()


OUT.mkdir(parents=True, exist_ok=True)
with sync_playwright() as p:
    browser = p.chromium.launch(executable_path=CHROME)
    for name, (width, height) in SIZES.items():
        page = browser.new_page(viewport={"width": width, "height": height})
        page.goto(f"{BASE}/app/connexion")
        page.get_by_label("Identifiant").fill("admin")
        page.get_by_label("Mot de passe").fill("admin")
        page.get_by_role("button", name="Se connecter").click()
        page.get_by_role("heading", name="Suivi des rapports").wait_for()
        page.get_by_role("link", name="Administration").click()
        page.get_by_role("heading", name="Administration", exact=True).wait_for()
        doublons = page.get_by_role("region", name="Biens en double probable")
        doublons.get_by_text("mesure avant correction").wait_for()

        fusionner_premier_groupe(page)
        historique = doublons.locator(".historique-fusions")
        bouton = historique.get_by_role("button", name="Annuler la fusion").first
        bouton.wait_for()
        historique.scroll_into_view_if_needed()
        page.screenshot(path=OUT / f"fusions-historique-{name}.png")

        page.once("dialog", lambda dialog: dialog.accept())
        bouton.click()
        historique.get_by_text("Fusion annulée").wait_for()
        page.wait_for_timeout(300)
        historique.locator(".table-scroll").evaluate("el => { el.scrollLeft = 0; }")
        historique.scroll_into_view_if_needed()
        page.screenshot(path=OUT / f"fusions-annulee-{name}.png")

        if name == "bureau":
            fusionner_premier_groupe(page)
            ligne = historique.locator("tbody tr").first
            ligne.get_by_role("button", name="Annuler la fusion").wait_for()
            with sqlite3.connect(DB) as db:  # someone corrects the kept property since
                (cible_id,) = db.execute(
                    "SELECT cible_id FROM fusions ORDER BY id DESC LIMIT 1"
                ).fetchone()
                db.execute("UPDATE biens SET surface = 71.5 WHERE id = ?", (cible_id,))
            page.once("dialog", lambda dialog: dialog.accept())
            ligne.get_by_role("button", name="Annuler la fusion").click()
            ligne.get_by_role("alert").wait_for()
            historique.scroll_into_view_if_needed()
            page.screenshot(path=OUT / f"fusions-refus-{name}.png")
        page.close()
    browser.close()
print(f"captures écrites dans {OUT}")
