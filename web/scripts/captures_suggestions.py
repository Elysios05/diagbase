"""Screenshots of the suggestions list and the completeness detail (390x844 and 1280x800).

Needs a running server with the build (`npm run build`, then
`uvicorn diagbase.main:app --port 8765`)
on a demo base (`diagbase demo --n 80`).
Usage: python web/scripts/captures_suggestions.py base_url out_dir [chrome_path]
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
        page.goto(f"{BASE}/app/questions")
        champ = page.get_by_label("Votre question")
        champ.press_sequentially("diagnostics à Val", delay=40)
        page.get_by_role("listbox").wait_for()
        champ.press("ArrowDown")
        page.screenshot(path=OUT / f"suggestions-{name}.png")
        champ.press("Enter")
        page.get_by_role("button", name="Poser la question").click()
        page.get_by_role("region", name="Réponse").wait_for()
        detail = page.get_by_text("Détail par colonne")
        if detail.count():
            detail.click()
        page.screenshot(path=OUT / f"completude-detail-{name}.png", full_page=True)
        page.close()
    browser.close()
