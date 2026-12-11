"""Screenshots for issue #135 (390x844 and 1280x800), for pull requests.

Needs a running server with the build (see captures.py) and a demo base with reports to review.
The script creates the account "invite.capture" with a provisional password (as an administrator),
so rebuild the base before running it again.
Screens: "Mon compte" opened in place of the dashboard (provisional password), questions as a
visitor (no history), and the "force validation" warning in a review.
Usage: python web/scripts/captures_incoherences.py [base_url] [out_dir] [chrome_path]
"""

from __future__ import annotations

import sys
from pathlib import Path

from playwright.sync_api import Page, sync_playwright

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://localhost:8765"
OUT = Path(sys.argv[2] if len(sys.argv) > 2 else "docs/captures/react")
CHROME = sys.argv[3] if len(sys.argv) > 3 else None
SIZES = {"mobile": (390, 844), "bureau": (1280, 800)}
INVITE, PROVISOIRE = "invite.capture", "Provisoire-2026"


def login(page: Page, who: str, password: str | None = None) -> None:
    page.goto(f"{BASE}/app/connexion")
    page.get_by_label("Identifiant").fill(who)
    page.get_by_label("Mot de passe").fill(password or who)
    page.get_by_role("button", name="Se connecter").click()


OUT.mkdir(parents=True, exist_ok=True)
with sync_playwright() as p:
    browser = p.chromium.launch(executable_path=CHROME)
    admin = browser.new_context()
    page = admin.new_page()
    login(page, "admin")
    page.get_by_role("heading", level=1, name="Tableau de bord").wait_for()
    admin.request.post(
        f"{BASE}/api/admin/utilisateurs",
        data={
            "login": INVITE,
            "nom": "Invité Capture",
            "role": "lecteur",
            "mot_de_passe": PROVISOIRE,
        },
    )
    admin.close()

    for name, (width, height) in SIZES.items():
        context = browser.new_context(viewport={"width": width, "height": height})
        page = context.new_page()

        # 1. Provisional password: "Mon compte" opens in place of the dashboard.
        login(page, INVITE, PROVISOIRE)
        page.get_by_text("Votre mot de passe est provisoire").wait_for()
        page.screenshot(path=OUT / f"compte-provisoire-{name}.png")
        context.clear_cookies()

        # 2. Questions as a visitor: no history, export still offered.
        page.goto(f"{BASE}/app/questions")
        page.get_by_label("Votre question").fill("Quels DPE sont classés F ou G ?")
        page.get_by_role("button", name="Poser la question").click()
        page.get_by_role("button", name="Exporter en CSV").wait_for()
        page.get_by_role("complementary", name="Historique").scroll_into_view_if_needed()
        page.screenshot(path=OUT / f"questions-visiteur-{name}.png", full_page=True)

        # 3. Review: the "force validation" warning.
        login(page, "relecteur")
        page.get_by_role("heading", level=1, name="Tableau de bord").wait_for()
        page.goto(f"{BASE}/app/revue")
        page.get_by_role("button", name="Commencer la revue").click()
        page.get_by_role("button", name="Enregistrer la décision").wait_for()
        page.get_by_text("Forcer la validation", exact=True).click()
        page.get_by_text("Forcer accepte aussi").scroll_into_view_if_needed()
        page.screenshot(path=OUT / f"revue-forcer-{name}.png")
        page.get_by_role("button", name="Libérer sans décider").click()
        context.close()
    browser.close()
