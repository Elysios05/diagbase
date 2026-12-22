"""Screenshots of the domain selector (P3-1b, issue #205), 390x844 and 1280x800.

Header with the selector (and its choices, on a desktop screen), the follow-up list filtered
on the invoices, and the generic detail of an invoice. Needs a running server with the build
(`npm run build`, then `uvicorn diagbase.main:app --port 8765`) on a demo base holding
invoices: the real estate demo plus the documents of each showcase domain, deposited and
processed.
Usage: python web/scripts/captures_domaines.py base_url out_dir facture_id [chrome_path]
"""

from __future__ import annotations

import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

BASE = sys.argv[1]
OUT = Path(sys.argv[2])
FACTURE = sys.argv[3]
CHROME = sys.argv[4] if len(sys.argv) > 4 else None
SIZES = {"mobile": (390, 844), "bureau": (1280, 800)}

OUT.mkdir(parents=True, exist_ok=True)
with sync_playwright() as p:
    browser = p.chromium.launch(executable_path=CHROME)
    for name, (width, height) in SIZES.items():
        page = browser.new_page(viewport={"width": width, "height": height})
        page.goto(f"{BASE}/app/suivi")
        selecteur = page.locator(".selecteur-domaine select")
        selecteur.wait_for()
        page.get_by_text("actualisé automatiquement").wait_for()
        page.screenshot(path=OUT / f"domaine-selecteur-{name}.png")
        if name == "bureau":
            # A native <select> list is drawn by the system, outside the page: show its
            # choices by making it a list box for the picture.
            selecteur.evaluate("el => { el.size = 5; }")
            page.screenshot(path=OUT / f"domaine-selecteur-choix-{name}.png")
            selecteur.evaluate("el => { el.size = 0; }")
        selecteur.select_option("factures")
        page.get_by_role("link", name="facture_0001.pdf").wait_for()
        page.screenshot(path=OUT / f"domaine-suivi-factures-{name}.png", full_page=True)
        page.goto(f"{BASE}/app/rapports/{FACTURE}")
        titre = page.get_by_role("heading", name="Ce qui a été lu dans le document")
        titre.wait_for()
        titre.scroll_into_view_if_needed()
        page.screenshot(path=OUT / f"domaine-facture-detail-{name}.png")
        page.close()
    browser.close()
