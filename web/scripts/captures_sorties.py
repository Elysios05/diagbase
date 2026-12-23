"""Screenshots of the outputs (issue #215), 390x844 and 1280x800.

Export links of the follow-up and of the review queue, a .zip archive deposited (one result per
document), and the webhooks section of the administration (a webhook added, a test queued: the
worker is not running, so nothing leaves the machine). Needs a running server with the build
(`npm run build`, then `uvicorn diagbase.main:app --port 8765`, without embedded worker) on a
demo base.
Usage: python web/scripts/captures_sorties.py base_url out_dir [chrome_path]
"""

from __future__ import annotations

import io
import sys
import zipfile
from pathlib import Path

from playwright.sync_api import Page, sync_playwright

BASE = sys.argv[1]
OUT = Path(sys.argv[2])
CHROME = sys.argv[3] if len(sys.argv) > 3 else None
SIZES = {"mobile": (390, 844), "bureau": (1280, 800)}


def login(page: Page, who: str) -> None:
    page.goto(f"{BASE}/app/connexion")
    page.get_by_label("Identifiant").fill(who)
    page.get_by_label("Mot de passe").fill(who)
    page.get_by_role("button", name="Se connecter").click()
    page.get_by_role("heading", level=1, name="Tableau de bord").wait_for()


def archive(name: str) -> bytes:
    """A tiny synthetic archive: a text PDF, a trapped path and a file that is no document."""
    from reportlab.pdfgen import canvas

    pdf = io.BytesIO()
    c = canvas.Canvas(pdf)
    c.drawString(72, 760, f"Document fictif ({name})")
    c.save()
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("lot/document-fictif.pdf", pdf.getvalue())
        z.writestr("../hors-archive.pdf", pdf.getvalue())
        z.writestr("lot/notes.txt", "pas un document")
    return buf.getvalue()


OUT.mkdir(parents=True, exist_ok=True)
with sync_playwright() as p:
    browser = p.chromium.launch(executable_path=CHROME)
    for name, (width, height) in SIZES.items():
        context = browser.new_context(viewport={"width": width, "height": height})
        page = context.new_page()
        login(page, "admin")

        page.goto(f"{BASE}/app/suivi")
        page.get_by_text("actualisé automatiquement").wait_for()
        page.screenshot(path=OUT / f"sorties-suivi-export-{name}.png")

        page.goto(f"{BASE}/app/revue")
        page.get_by_role("link", name="Exporter en Excel").wait_for()
        page.screenshot(path=OUT / f"sorties-revue-export-{name}.png")

        page.goto(f"{BASE}/app/depot")
        page.get_by_label("Choisir des fichiers").set_input_files(
            files=[
                {"name": f"lot-{name}.zip", "mimeType": "application/zip", "buffer": archive(name)}
            ]
        )
        page.get_by_role("button", name="Déposer le fichier").click()
        page.get_by_text("document(s) dans l'archive").wait_for()
        page.screenshot(path=OUT / f"sorties-depot-zip-{name}.png")

        page.goto(f"{BASE}/app/admin#webhooks")
        section = page.get_by_role("region", name="Webhooks")
        form = section.get_by_role("form", name="Ajouter un webhook")
        form.get_by_label("Adresse de réception").fill(
            f"https://recepteur.exemple.test/diagbase-{name}"
        )
        form.get_by_role("button", name="Ajouter le webhook").click()
        section.get_by_text("affiché une seule fois").wait_for()
        section.get_by_role("button", name="Tester").last.click()
        section.get_by_text("Test mis en file").wait_for()
        section.get_by_role("table", name="Journal des envois").wait_for()
        # Clicking "Tester" scrolls the narrow table sideways: show it from its first column.
        section.locator(".table-scroll").first.evaluate("el => { el.scrollLeft = 0; }")
        section.scroll_into_view_if_needed()
        section.screenshot(path=OUT / f"sorties-webhooks-{name}.png")
        context.close()
    browser.close()
