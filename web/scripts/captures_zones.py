"""Screenshots for issue #105 (390x844 and 1280x800): page of the PDF with the zone of the
chosen value framed, and the fields sorted by confidence, in the review and the detail.

Zones come from the worker (#103, ``Rapport.positions``) and levels from ``quality.confiance``
(#104): nothing is faked. Needs a running server with the build and a fresh demo base (see
captures.py).
Usage: python web/scripts/captures_zones.py [base_url] [out_dir] [chrome_path]
"""

from __future__ import annotations

import re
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


def review_report(page: Page) -> int:
    """First PDF report under review."""
    r = page.request.get(f"{BASE}/api/rapports?statut=REVIEW_REQUIRED&limite=300")
    assert r.ok, r.text()
    return next(x["id"] for x in r.json()["rapports"] if x["format"] == "pdf")


OUT.mkdir(parents=True, exist_ok=True)
with sync_playwright() as p:
    browser = p.chromium.launch(executable_path=CHROME)
    for name, (width, height) in SIZES.items():
        context = browser.new_context(viewport={"width": width, "height": height})
        page = context.new_page()
        login(page, "relecteur")
        rid = review_report(page)

        # Review at opening: the most doubtful field is chosen, its zone framed on its page;
        # the page beside the list (below it on a phone).
        page.goto(f"{BASE}/app/revue/{rid}")
        page.locator(".page-image img").wait_for()
        page.wait_for_load_state("networkidle")
        page.screenshot(path=OUT / f"zones-revue-{name}.png")

        # A click on a sure field moves the frame (and brings it into view).
        liste = page.get_by_role("region", name="Confiance par champ")
        liste.get_by_role("button", name=re.compile("^Sûre")).first.click()
        page.locator(".zone").first.wait_for()
        page.wait_for_timeout(600)  # smooth scroll
        page.screenshot(path=OUT / f"zones-revue-choix-{name}.png")

        # A field that was not found: said in words under the page, nothing framed.
        manquant = liste.get_by_role("button").filter(
            has_text=re.compile("introuvable dans le document|Non retrouvé", re.IGNORECASE)
        )
        absent = OUT / f"zones-revue-absent-{name}.png"
        if manquant.count() > 0:
            manquant.first.click()
            page.locator(".page-choisi").scroll_into_view_if_needed()
            page.screenshot(path=absent)
        else:
            absent.unlink(missing_ok=True)  # never leave an outdated capture

        # Detail: the same list and page.
        page.goto(f"{BASE}/app/rapports/{rid}")
        page.get_by_role("heading", name="Document", exact=True).wait_for()
        page.get_by_role("button", name="Sûre").first.click()
        page.locator(".zone").first.wait_for()
        page.wait_for_timeout(600)
        page.screenshot(path=OUT / f"zones-detail-{name}.png")
        context.close()
    browser.close()
