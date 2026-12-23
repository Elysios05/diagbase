"""Screenshots for issue #220 (390x844 and 1280x800), for pull requests: a combined answer of
the assistant (numbered table, then the passages of the documents kept by the query), and a
passage opened framed on its page, in place.

Needs a running server with the build (see captures.py) and an extracted demo base
(`diagbase demo --n 60`).
Usage: python web/scripts/captures_combinee.py [base_url] [out_dir] [chrome_path]
"""

from __future__ import annotations

import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://localhost:8765"
OUT = Path(sys.argv[2] if len(sys.argv) > 2 else "docs/captures/react")
CHROME = sys.argv[3] if len(sys.argv) > 3 else None
SIZES = {"mobile": (390, 844), "bureau": (1280, 800)}
QUESTION = "Les diagnostics amiante positifs : que disent les rapports sur les matériaux ?"

OUT.mkdir(parents=True, exist_ok=True)
with sync_playwright() as p:
    browser = p.chromium.launch(executable_path=CHROME)
    for name, (width, height) in SIZES.items():
        context = browser.new_context(viewport={"width": width, "height": height})
        page = context.new_page()
        page.emulate_media(reduced_motion="reduce")
        page.goto(f"{BASE}/app/assistant")
        page.get_by_label("Votre question").fill(QUESTION)
        page.get_by_role("button", name="Demander").click()
        page.get_by_text("J'ai cherché dans").last.wait_for()

        # 1. The answer: route, table with numbered lines, start of the sources.
        page.get_by_role("columnheader", name="Ligne").scroll_into_view_if_needed()
        page.screenshot(path=OUT / f"assistant-combinee-{name}.png")

        # 2. The first source opened in place: its page, the passage framed.
        source = page.get_by_role("list", name="Sources").get_by_role("listitem").first
        source.get_by_role("button", name="Voir dans la page").click()
        source.locator(".zone-passage").first.wait_for()
        page.wait_for_timeout(800)  # the page image
        source.locator(".zone-passage").first.scroll_into_view_if_needed()
        page.screenshot(path=OUT / f"assistant-combinee-page-{name}.png")
        context.close()
    browser.close()
