"""Screenshots for issue #129, contextual help (390x844 and 1280x800), for pull requests.

Needs a running server with the build (see captures.py) and a demo base with reports to review.
Three screens with the help panel open: dashboard (administrator), review of a report (a step
hovered: its element is highlighted) and questions (after a question).
Reduced motion is requested so that the highlight is captured without its pulse.
Usage: python web/scripts/captures_aide.py [base_url] [out_dir] [chrome_path]
"""

from __future__ import annotations

import sys
from pathlib import Path

from playwright.sync_api import Page, sync_playwright

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://localhost:8765"
OUT = Path(sys.argv[2] if len(sys.argv) > 2 else "docs/captures/react")
CHROME = sys.argv[3] if len(sys.argv) > 3 else None
SIZES = {"mobile": (390, 844), "bureau": (1280, 800)}


def login(page: Page, who: str) -> None:
    page.goto(f"{BASE}/app/connexion")
    page.get_by_label("Identifiant").fill(who)
    page.get_by_label("Mot de passe").fill(who)
    page.get_by_role("button", name="Se connecter").click()
    page.get_by_role("heading", level=1, name="Tableau de bord").wait_for()


def open_help(page: Page) -> None:
    page.get_by_role("button", name="Aide sur cet écran").click()
    page.locator("#aide-panneau").wait_for()


OUT.mkdir(parents=True, exist_ok=True)
with sync_playwright() as p:
    browser = p.chromium.launch(executable_path=CHROME)
    for name, (width, height) in SIZES.items():
        context = browser.new_context(viewport={"width": width, "height": height})
        page = context.new_page()
        page.emulate_media(reduced_motion="reduce")

        # 1. Dashboard, as an administrator.
        login(page, "admin")
        page.get_by_role("heading", name="Volumes par état").wait_for()
        open_help(page)
        page.screenshot(path=OUT / f"aide-tableau-{name}.png")
        page.keyboard.press("Escape")
        page.context.clear_cookies()

        # 2. Review of a report, a step hovered: the decisions are highlighted.
        login(page, "relecteur")
        page.goto(f"{BASE}/app/revue")
        page.get_by_role("button", name="Commencer la revue").click()
        page.get_by_role("button", name="Enregistrer la décision").wait_for()
        open_help(page)
        page.locator("#aide-panneau").get_by_role("button", name="Pour chaque désaccord").hover()
        page.wait_for_timeout(800)  # smooth scrolling, if any
        page.screenshot(path=OUT / f"aide-revue-{name}.png")
        page.keyboard.press("Escape")
        page.goto(f"{BASE}/app/revue")  # leaving releases nothing: the lock simply expires

        # 3. Questions, after a question; the FAQ entry about empty cells opened.
        page.goto(f"{BASE}/app/questions")
        page.get_by_label("Votre question").fill("Diagnostics électricité avec anomalies")
        page.get_by_role("button", name="Poser la question").click()
        page.get_by_role("region", name="Réponse").wait_for()
        open_help(page)
        page.get_by_text("Une case vide veut-elle dire « absent » ?").click()
        page.screenshot(path=OUT / f"aide-questions-{name}.png")
        context.close()
    browser.close()
