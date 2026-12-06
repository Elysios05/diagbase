"""Screenshots for issue #94, "Mon compte" (390x844 and 1280x800), for pull requests.

Needs a running server with the build (see captures.py) and the demo accounts. The script
gives the ``lecteur`` account a provisional password first (as an administrator would), so
the reminder band shows, then changes it from "Mon compte".
Usage: python web/scripts/captures_compte.py [base_url] [out_dir] [chrome_path]
"""

from __future__ import annotations

import sys
from pathlib import Path

from playwright.sync_api import Page, sync_playwright

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://localhost:8765"
OUT = Path(sys.argv[2] if len(sys.argv) > 2 else "docs/captures/react")
CHROME = sys.argv[3] if len(sys.argv) > 3 else None
SIZES = {"mobile": (390, 844), "bureau": (1280, 800)}
PROVISOIRE = "Provisoire-1"


def provisional_password(page: Page) -> None:
    """As the administrator: reset the reader's password (it becomes provisional)."""
    r = page.request.post(f"{BASE}/api/connexion", data={"login": "admin", "mot_de_passe": "admin"})
    jeton = r.json()["jeton"]
    r = page.request.put(
        f"{BASE}/api/admin/utilisateurs/lecteur/mot-de-passe",
        data={"mot_de_passe": PROVISOIRE},
        headers={"Authorization": f"Bearer {jeton}"},
    )
    assert r.ok, r.text()
    page.context.clear_cookies()


def login(page: Page, who: str, mot_de_passe: str) -> None:
    page.goto(f"{BASE}/app/connexion")
    page.get_by_label("Identifiant").fill(who)
    page.get_by_label("Mot de passe").fill(mot_de_passe)
    page.get_by_role("button", name="Se connecter").click()
    page.get_by_role("heading", level=1, name="Tableau de bord").wait_for()  # home page


def fill(page: Page, actuel: str, nouveau: str, confirmation: str) -> None:
    page.get_by_label("Mot de passe actuel").fill(actuel)
    page.get_by_label("Nouveau mot de passe").fill(nouveau)
    page.get_by_label("Confirmation").fill(confirmation)
    page.get_by_role("button", name="Changer le mot de passe").click()


OUT.mkdir(parents=True, exist_ok=True)
with sync_playwright() as p:
    browser = p.chromium.launch(executable_path=CHROME)
    for name, (width, height) in SIZES.items():
        context = browser.new_context(viewport={"width": width, "height": height})
        page = context.new_page()
        provisional_password(page)
        login(page, "lecteur", PROVISOIRE)
        page.get_by_text("Votre mot de passe est provisoire").wait_for()
        page.screenshot(path=OUT / f"compte-bandeau-{name}.png")

        page.get_by_role("link", name="Choisissez-en un nouveau").click()
        page.get_by_role("heading", name="Mon compte").wait_for()
        fill(page, "pas-le-bon-1", "Nouveau-2026x", "Nouveau-2026x")
        page.get_by_role("alert").wait_for()
        page.screenshot(path=OUT / f"compte-refus-{name}.png")

        fill(page, PROVISOIRE, "Nouveau-2026x", "Nouveau-2026x")
        page.get_by_text("Mot de passe changé.").wait_for()
        page.screenshot(path=OUT / f"compte-ok-{name}.png")
        context.close()
    browser.close()
