"""Screenshots for issue #156 (390x844 and 1280x800), for pull requests: the assistant (documents,
then help), a cited passage opened on its page, the help panel's assistant, the /aide page, and
the history of a report's values.

Needs a running server with the build (see captures.py) and an extracted demo base
(`diagbase demo --n 80`).
Usage: python web/scripts/captures_assistant.py [base_url] [out_dir] [chrome_path]
"""

from __future__ import annotations

import sys
from pathlib import Path

from playwright.sync_api import Page, sync_playwright

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://localhost:8765"
OUT = Path(sys.argv[2] if len(sys.argv) > 2 else "docs/captures/react")
CHROME = sys.argv[3] if len(sys.argv) > 3 else None
SIZES = {"mobile": (390, 844), "bureau": (1280, 800)}


def demander(page: Page, question: str) -> None:
    page.get_by_label("Votre question").fill(question)
    page.get_by_role("button", name="Demander").click()
    page.get_by_text("J'ai cherché dans").last.wait_for()


def rapport_avec_historique(page: Page) -> int:
    rapports = page.request.get(f"{BASE}/api/rapports?limite=300").json()["rapports"]
    for r in rapports:
        if page.request.get(f"{BASE}/api/rapports/{r['id']}/historique").json():
            return int(r["id"])
    raise SystemExit("aucun rapport avec un historique de valeurs dans la base")


OUT.mkdir(parents=True, exist_ok=True)
with sync_playwright() as p:
    browser = p.chromium.launch(executable_path=CHROME)
    for name, (width, height) in SIZES.items():
        context = browser.new_context(viewport={"width": width, "height": height})
        page = context.new_page()
        page.emulate_media(reduced_motion="reduce")

        # 1. Documents: route explained, sources with highlighted words.
        page.goto(f"{BASE}/app/assistant")
        demander(page, "Selon les rapports, y a-t-il des indices d'infestation de termites ?")
        page.get_by_role("list", name="Sources").scroll_into_view_if_needed()
        page.screenshot(path=OUT / f"assistant-documents-{name}.png")

        # 2. The first source opened: the report on the passage's page, the passage framed.
        # (a PDF one: a Word document has no page to frame)
        sources = page.get_by_role("list", name="Sources").get_by_role("listitem")
        sources.filter(has_text=".pdf").first.get_by_role("link").click()
        page.locator(".zone-passage").first.wait_for()
        page.wait_for_timeout(800)  # the page image, then the scroll to the passage
        page.screenshot(path=OUT / f"assistant-passage-{name}.png")

        # 3. Help: a section of the guide, in the help panel this time.
        page.goto(f"{BASE}/app/questions")
        page.get_by_role("button", name="Aide sur cet écran").click()
        panneau = page.locator("#aide-panneau")
        champ = panneau.get_by_label("Demandez à l'assistant")
        champ.fill("Comment exporter les résultats en Excel ?")
        panneau.get_by_role("button", name="Demander").click()
        panneau.get_by_text("J'ai cherché dans").wait_for()
        panneau.get_by_role("list", name="Sources").scroll_into_view_if_needed()
        page.screenshot(path=OUT / f"assistant-aide-{name}.png")

        # 4. The guide page, opened on a section (link of the assistant).
        panneau.get_by_role("link", name="Lire cette section du guide").first.click()
        page.keyboard.press("Escape")
        page.wait_for_timeout(500)
        page.screenshot(path=OUT / f"aide-guide-{name}.png")

        # 5. History of the values of a report.
        rid = rapport_avec_historique(page)
        page.goto(f"{BASE}/app/rapports/{rid}")
        titre = page.get_by_role("heading", name="Historique des valeurs")
        page.locator("table.historique-valeurs").wait_for()
        titre.scroll_into_view_if_needed()
        page.screenshot(path=OUT / f"rapport-historique-{name}.png")
        context.close()
    browser.close()
