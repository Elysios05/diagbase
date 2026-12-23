"""Every desktop screenshot shown in the README (1280x800), in one run, light theme.

Refreshes the pictures by name, so the guides that show the same files follow. The home pages
(``refonte-*``) come from captures_refonte.py. Needs a running server with the build and an
extracted demo base holding every domain (`diagbase demo --domaine tous --n 80`).
Usage: python web/scripts/captures_readme.py [base_url] [out_dir] [chrome_path]
"""

from __future__ import annotations

import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://localhost:8765"
OUT = Path(sys.argv[2] if len(sys.argv) > 2 else "docs/captures/react")
CHROME = sys.argv[3] if len(sys.argv) > 3 else None
DOCUMENTS = "Selon les rapports, y a-t-il des indices d'infestation de termites ?"
COMBINEE = "Les diagnostics amiante positifs : que disent les rapports sur les matériaux ?"

OUT.mkdir(parents=True, exist_ok=True)
with sync_playwright() as p:
    browser = p.chromium.launch(executable_path=CHROME)
    context = browser.new_context(
        viewport={"width": 1280, "height": 800}, color_scheme="light", reduced_motion="reduce"
    )
    page = context.new_page()
    page.goto(f"{BASE}/app/connexion")
    page.get_by_label("Identifiant").fill("relecteur")
    page.get_by_label("Mot de passe").fill("relecteur")
    page.get_by_role("button", name="Se connecter").click()
    page.wait_for_url("**/tableau-de-bord")
    rapports = page.request.get(f"{BASE}/api/rapports?limite=300").json()["rapports"]

    # Review: the most doubtful value, framed on its page.
    revue = next(
        r["id"] for r in rapports if r["statut"] == "REVIEW_REQUIRED" and r["format"] == "pdf"
    )
    page.goto(f"{BASE}/app/revue/{revue}")
    page.locator(".page-image img").wait_for()
    page.wait_for_load_state("networkidle")
    page.screenshot(path=OUT / "zones-revue-bureau.png")

    # Assistant: passages alone, then the combined answer (real estate).
    page.locator(".selecteur-domaine select").select_option("immobilier")
    for nom, question in (("documents", DOCUMENTS), ("combinee", COMBINEE)):
        page.goto(f"{BASE}/app/assistant")
        page.get_by_label("Votre question").fill(question)
        page.get_by_role("button", name="Demander").click()
        page.get_by_text("J'ai cherché dans").last.wait_for()
        page.wait_for_load_state("networkidle")
        page.screenshot(path=OUT / f"assistant-{nom}-bureau.png")

    # Questions: an example, with the executed SQL.
    page.goto(f"{BASE}/app/questions")
    page.get_by_role("button", name="Diagnostics électricité avec anomalies à Valbrune").click()
    page.get_by_role("button", name="Poser la question").click()
    page.get_by_role("region", name="Réponse").wait_for()
    page.get_by_text("SQL exécuté", exact=True).click()
    page.screenshot(path=OUT / "questions-reponse-bureau.png")

    # Invoices: the filtered list, then the detail of one invoice.
    page.locator(".selecteur-domaine select").select_option("factures")
    page.goto(f"{BASE}/app/suivi")
    facture = page.get_by_role("link", name="facture_0001.pdf")
    facture.wait_for()
    page.screenshot(path=OUT / "domaine-suivi-factures-bureau.png")
    facture.click()
    titre = page.get_by_role("heading", name="Ce qui a été lu dans le document")
    titre.wait_for()
    page.screenshot(path=OUT / "domaine-facture-detail-bureau.png")
    browser.close()
