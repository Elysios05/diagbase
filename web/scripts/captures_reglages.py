"""Screenshots for issues #73, #75 and #76 (390x844 and 1280x800), for pull requests.

Needs a running server with the build (see captures.py). For the silent-worker alert, store
an old heartbeat for a named worker first (``worker_battement:<name>`` in ``parametres``);
for the cadastral picture, give a property the reference ``MH 0019``.
Usage: python web/scripts/captures_reglages.py [base_url] [out_dir] [chrome_path]
"""

from __future__ import annotations

import sys
from pathlib import Path

from playwright.sync_api import Page, sync_playwright

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://localhost:8765"
OUT = Path(sys.argv[2] if len(sys.argv) > 2 else "docs/captures/react")
CHROME = sys.argv[3] if len(sys.argv) > 3 else None
SIZES = {"mobile": (390, 844), "bureau": (1280, 800)}
PLAFOND = "Extractions lancées par minute au plus (0 = sans plafond)"
DELAI = "Alerte « worker silencieux » après (minutes, 1 à 1440)"


def login(page: Page, who: str) -> None:
    page.goto(f"{BASE}/app/connexion")
    page.get_by_label("Identifiant").fill(who)
    page.get_by_label("Mot de passe").fill(who)
    page.get_by_role("button", name="Se connecter").click()
    page.get_by_role("button", name="Se déconnecter").wait_for()


OUT.mkdir(parents=True, exist_ok=True)
with sync_playwright() as p:
    browser = p.chromium.launch(executable_path=CHROME)
    for name, (width, height) in SIZES.items():
        context = browser.new_context(viewport={"width": width, "height": height})
        page = context.new_page()
        login(page, "admin")
        page.wait_for_load_state("networkidle")
        page.screenshot(path=OUT / f"accueil-{name}.png")
        sante = page.get_by_role("region", name="Santé du système")
        sante.get_by_role("list", name="Workers silencieux").wait_for()
        sante.scroll_into_view_if_needed()
        page.wait_for_timeout(300)
        sante.screenshot(path=OUT / f"sante-alerte-{name}.png")

        page.goto(f"{BASE}/app/admin")
        reglages = page.get_by_role("region", name="Réglages")
        reglages.get_by_label(PLAFOND).fill("30")
        reglages.get_by_role("button", name="Enregistrer le plafond").click()
        reglages.get_by_text("Plafond enregistré").wait_for()
        reglages.get_by_label(DELAI).fill("10")
        reglages.get_by_role("button", name="Enregistrer le délai").click()
        reglages.get_by_text("Délai d'alerte").wait_for()
        reglages.scroll_into_view_if_needed()
        page.wait_for_timeout(300)
        page.add_style_tag(content=".topbar { position: static !important }")
        reglages.screenshot(path=OUT / f"reglages-{name}.png")
        # Put the values back for the next size.
        reglages.get_by_label(PLAFOND).fill("0")
        reglages.get_by_role("button", name="Enregistrer le plafond").click()
        reglages.get_by_text("Plafond retiré").wait_for()
        reglages.get_by_label(DELAI).fill("5")
        reglages.get_by_role("button", name="Enregistrer le délai").click()
        reglages.get_by_text("10 → 5").wait_for()

        section = page.get_by_role("region", name="Standardiser une valeur")
        section.get_by_label("Champ").select_option("bien.reference_cadastrale")
        section.get_by_label("Écriture à remplacer").fill("MH 0019")
        section.get_by_label("Écriture retenue").fill("SV 0306")
        section.get_by_role("button", name="Prévisualiser").click()
        section.get_by_label("Motif de la confirmation (journalisé)").wait_for()
        section.scroll_into_view_if_needed()
        page.wait_for_timeout(300)
        section.screenshot(path=OUT / f"cadastre-motif-{name}.png")
        context.close()
    browser.close()
