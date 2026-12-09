"""Screenshots for issues #24 and #52 (390x844 and 1280x800), for pull requests.

Questions screen with French column headings and the expert mode; deposit screen announcing
PDF and Word; detail and review of a Word (.docx) report, which show the extracted text in
place of the PDF viewer. Needs a running server with the build and a fresh demo base (see
captures.py); the demo holds Word reports.
Usage: python web/scripts/captures_finitions.py [base_url] [out_dir] [chrome_path]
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


def word_report(page: Page, statut: str) -> int:
    """First Word report in the given state (the demo deposits some)."""
    r = page.request.get(f"{BASE}/api/rapports?statut={statut}&limite=300")
    assert r.ok, r.text()
    return next(x["id"] for x in r.json()["rapports"] if x["format"] == "docx")


OUT.mkdir(parents=True, exist_ok=True)
with sync_playwright() as p:
    browser = p.chromium.launch(executable_path=CHROME)
    for name, (width, height) in SIZES.items():
        context = browser.new_context(viewport={"width": width, "height": height})
        page = context.new_page()
        login(page, "relecteur")

        # #24: the answer table with hand-written French headings.
        page.goto(f"{BASE}/app/questions")
        page.get_by_label("Votre question").fill("Quels DPE sont classés F ou G ?")
        page.get_by_role("button", name="Poser la question").click()
        page.locator("table.resultats-requete").wait_for()
        page.locator("table.resultats-requete").scroll_into_view_if_needed()
        page.screenshot(path=OUT / f"questions-libelles-{name}.png")

        # #24: expert mode, column and operator lists in plain French.
        page.goto(f"{BASE}/app/questions")
        page.get_by_text("Mode expert : filtres sans IA").click()
        page.get_by_label("Colonne 1").select_option("annee_construction")
        page.get_by_label("Opérateur 1").select_option("<")
        page.get_by_label("Valeur 1").fill("1949")
        page.get_by_role("button", name="Ajouter un filtre").click()
        page.get_by_label("Colonne 2").select_option("classe")
        page.get_by_label("Opérateur 2").select_option("parmi")
        page.get_by_label("Valeur 2").fill("F ; G")
        page.get_by_label("Colonne 2").scroll_into_view_if_needed()
        page.screenshot(path=OUT / f"questions-expert-{name}.png")

        # #52: the deposit screen announces PDF and Word.
        page.goto(f"{BASE}/app/depot")
        page.get_by_text("Formats acceptés").wait_for()
        page.screenshot(path=OUT / f"depot-word-{name}.png")

        # #52: detail of a Word report: download link and extracted text.
        rid = word_report(page, "COMMITTED")
        page.goto(f"{BASE}/app/rapports/{rid}")
        page.get_by_role("heading", name="Texte du document Word").wait_for()
        page.screenshot(path=OUT / f"rapport-word-{name}.png")
        page.get_by_role("heading", name="Texte du document Word").scroll_into_view_if_needed()
        page.screenshot(path=OUT / f"rapport-word-texte-{name}.png")

        # #52: review of a Word report: the text in place of the PDF viewer.
        rid = word_report(page, "REVIEW_REQUIRED")
        page.goto(f"{BASE}/app/revue/{rid}")
        page.get_by_role("heading", name="Texte du document Word").wait_for()
        page.locator(".texte-extrait").wait_for()
        page.screenshot(path=OUT / f"revue-word-{name}.png")
        # Leave the lock for the next size.
        page.request.delete(f"{BASE}/api/revue/{rid}/verrou")
        context.close()
    browser.close()
