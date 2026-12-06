"""Screenshots of the React screens (390x844 and 1280x800) for pull requests.

Needs a running server with the build: `npm run build` then
`uvicorn diagbase.main:app --port 8765`, and a fresh demo base (`diagbase demo --n 80`: the
step "decision per cause" needs several causes; it consumes them, so rebuild the base
before running the script again).
Usage: python web/scripts/captures.py [base_url] [out_dir] [chrome_path]
"""

from __future__ import annotations

import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://localhost:8765"
OUT = Path(sys.argv[2] if len(sys.argv) > 2 else "docs/captures/react")
CHROME = sys.argv[3] if len(sys.argv) > 3 else None
SIZES = {"mobile": (390, 844), "bureau": (1280, 800)}

OUT.mkdir(parents=True, exist_ok=True)
with sync_playwright() as p:
    browser = p.chromium.launch(executable_path=CHROME)
    for name, (width, height) in SIZES.items():
        page = browser.new_page(viewport={"width": width, "height": height})
        page.goto(f"{BASE}/app/connexion")
        page.get_by_role("heading", name="Se connecter").wait_for()
        page.screenshot(path=OUT / f"connexion-{name}.png")

        page.get_by_label("Identifiant").fill("lecteur")
        page.get_by_label("Mot de passe").fill("mauvais")
        page.get_by_role("button", name="Se connecter").click()
        page.get_by_role("alert").wait_for()
        page.screenshot(path=OUT / f"connexion-erreur-{name}.png")

        page.get_by_label("Mot de passe").fill("relecteur")
        page.get_by_label("Identifiant").fill("relecteur")
        page.get_by_role("button", name="Se connecter").click()
        page.get_by_role("heading", name="Suivi des rapports").wait_for()
        page.locator("table.data tbody tr").first.wait_for()
        page.screenshot(path=OUT / f"suivi-{name}.png")

        page.get_by_role("button", name="À revoir").click()
        page.wait_for_url("**statut=REVIEW_REQUIRED")
        page.wait_for_timeout(300)
        page.screenshot(path=OUT / f"suivi-filtre-{name}.png")

        # Detail of a report under review, with its explained score (whole page).
        page.locator("table.data tbody tr a").first.click()
        page.get_by_role("heading", name="Score qualité expliqué").wait_for()
        page.locator(".score-synthese").wait_for()
        page.screenshot(path=OUT / f"detail-{name}.png", full_page=True)

        # Review queue, then the first report of the queue.
        page.get_by_role("link", name="Revue", exact=True).click()
        page.get_by_role("heading", name="File de revue").wait_for()
        page.locator("table.data tbody tr").first.wait_for()
        page.screenshot(path=OUT / f"revue-file-{name}.png")

        page.locator("table.data tbody tr a").first.click()
        page.locator("fieldset.desaccord").first.wait_for()
        page.wait_for_timeout(500)  # lock taken, choices enabled
        page.screenshot(path=OUT / f"revue-{name}.png")

        # Correct a field by hand (the box appears for the fields the server allows).
        page.get_by_text("Tous les champs extraits").click()
        saisie = page.get_by_role("textbox", name="Corriger Ville")
        saisie.fill("Valbrune-sur-Mer")
        saisie.scroll_into_view_if_needed()
        page.screenshot(path=OUT / f"revue-correction-{name}.png")
        saisie.fill("")

        # The other actions, both forms open.
        page.get_by_text("Forcer la validation").click()
        page.get_by_text("Rejeter le rapport").click()
        page.locator(".sideactions").scroll_into_view_if_needed()
        page.screenshot(path=OUT / f"revue-actions-{name}.png")

        for radio in page.locator("fieldset.desaccord").all():
            radio.get_by_role("radio").first.check()
        page.get_by_role("button", name="Enregistrer la décision").click()
        page.get_by_role("status").wait_for()
        page.screenshot(path=OUT / f"revue-resultat-{name}.png")

        # Next report, rejected (the browser asks for confirmation first).
        page.get_by_role("button", name="Rapport suivant").click()
        page.get_by_role("button", name="Relancer l'extraction").wait_for()
        page.wait_for_timeout(500)  # lock taken
        page.get_by_text("Rejeter le rapport").click()
        page.get_by_role("textbox", name="Motif du rejet").fill("doublon d'un dépôt précédent")
        page.once("dialog", lambda dialog: dialog.accept())
        page.get_by_role("button", name="Rejeter ce rapport").click()
        page.get_by_role("status").wait_for()
        page.screenshot(path=OUT / f"revue-rejet-{name}.png")

        # One decision for a whole cause, from the queue.
        page.get_by_role("navigation").get_by_role("link", name="Revue", exact=True).click()
        page.get_by_role("heading", name="Causes les plus fréquentes").wait_for()
        page.once("dialog", lambda dialog: dialog.accept())
        page.get_by_role("button", name="Appliquer à").first.click()
        page.locator("section.panel output.flash-ok").wait_for()
        page.screenshot(path=OUT / f"revue-lot-{name}.png")

        # Deposit: a new PDF, a copy of an already filed report, a file that is not a PDF.
        classe = page.request.get(f"{BASE}/api/rapports?statut=COMMITTED&limite=1").json()
        copie = page.request.get(f"{BASE}/api/rapports/{classe['rapports'][0]['id']}/pdf").body()
        nouveau = f"%PDF-1.4\n% capture {name}\n%%EOF\n".encode()
        pdf = "application/pdf"
        page.get_by_role("navigation").get_by_role("link", name="Dépôt").click()
        page.get_by_role("heading", name="Déposer des rapports").wait_for()
        page.get_by_label("Choisir des fichiers").set_input_files(
            [
                {"name": f"dpe_nouveau_{name}.pdf", "mimeType": pdf, "buffer": nouveau},
                {"name": "copie_deja_classee.pdf", "mimeType": pdf, "buffer": copie},
                {"name": "notes_visite.txt", "mimeType": "text/plain", "buffer": b"notes"},
            ]
        )
        page.screenshot(path=OUT / f"depot-choix-{name}.png", full_page=True)
        page.get_by_role("button", name="Déposer les 3 fichiers").click()
        page.get_by_role("link", name="Suivre la file").wait_for()
        page.screenshot(path=OUT / f"depot-resultat-{name}.png", full_page=True)
        page.close()
    browser.close()
print(f"captures écrites dans {OUT}")
