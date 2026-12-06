"""Screenshots of the report actions (390x844 and 1280x800) for pull requests: restart a
report in error (#87), reclassify a report (#66), confirm a cadastral alias with a reason (#82).

Needs a running server with the build (`npm run build`, then
`uvicorn diagbase.main:app --port 8765`) on a fresh demo base (`diagbase init` then
`diagbase demo --n 40`). The script prepares the SQLite base by hand: one report under review
is put in ERROR, and a cadastral disagreement (MH 0019 / SV 0306, fictitious) is added to
another one, so that the server's refusal can be shown.
Usage: python web/scripts/captures_actions_rapport.py base_url out_dir sqlite_path [chrome_path]
"""

from __future__ import annotations

import json
import sqlite3
import sys
from pathlib import Path

from playwright.sync_api import Page, sync_playwright

BASE = sys.argv[1]
OUT = Path(sys.argv[2])
DB = sys.argv[3]
CHROME = sys.argv[4] if len(sys.argv) > 4 else None
SIZES = {"mobile": (390, 844), "bureau": (1280, 800)}

CADASTRE = {
    "champ": "bien.reference_cadastrale",
    "valeur_ia": "MH 0019",
    "valeur_reference": "SV 0306",
    "critere": "concordance_reference",
    "message": "Le document indique « MH 0019 », la référence « SV 0306 ».",
    "reference": None,
}


def preparer() -> dict[str, int]:
    """Two reports per size, taken from those under review: one in error, one with a parcel."""
    with sqlite3.connect(DB) as db:
        ids = [
            i
            for (i,) in db.execute(
                "SELECT id FROM rapports WHERE statut = 'REVIEW_REQUIRED' ORDER BY id"
            )
        ]
        choisis: dict[str, int] = {}
        for n, name in enumerate(SIZES):
            erreur, parcelle = ids[2 * n], ids[2 * n + 1]
            db.execute(
                "UPDATE rapports SET statut = 'ERROR', message_erreur = ? WHERE id = ?",
                ("versement impossible : base indisponible (exemple)", erreur),
            )
            (evaluation,) = db.execute(
                "SELECT evaluation FROM rapports WHERE id = ?", (parcelle,)
            ).fetchone()
            ev = json.loads(evaluation)
            ev["desaccords"] = [CADASTRE]
            db.execute(
                "UPDATE rapports SET evaluation = ? WHERE id = ?", (json.dumps(ev), parcelle)
            )
            choisis[f"erreur-{name}"] = erreur
            choisis[f"parcelle-{name}"] = parcelle
    return choisis


def connexion(page: Page, qui: str) -> None:
    page.goto(f"{BASE}/app/connexion")
    page.get_by_label("Identifiant").fill(qui)
    page.get_by_label("Mot de passe").fill(qui)
    page.get_by_role("button", name="Se connecter").click()
    page.wait_for_url("**/tableau-de-bord")


ids = preparer()
OUT.mkdir(parents=True, exist_ok=True)
with sync_playwright() as p:
    browser = p.chromium.launch(executable_path=CHROME)
    for name, (width, height) in SIZES.items():
        page = browser.new_page(viewport={"width": width, "height": height})
        connexion(page, "admin")

        # #87 and #66 on the detail screen of a report in error.
        rid = ids[f"erreur-{name}"]
        page.goto(f"{BASE}/app/rapports/{rid}")
        actions = page.get_by_role("heading", name="Actions sur le rapport")
        actions.wait_for()
        page.get_by_text("Relancer le rapport en erreur").click()
        page.get_by_text("Reclasser (mauvais type de diagnostic)").click()
        page.get_by_label("Nouveau type").locator("option").nth(1).wait_for(state="attached")
        page.get_by_label("Motif de la relance (obligatoire, journalisé)").fill(
            "PDF remplacé par le diagnostiqueur"
        )
        actions.scroll_into_view_if_needed()
        page.screenshot(path=OUT / f"actions-rapport-{name}.png")

        page.once("dialog", lambda dialog: dialog.accept())
        page.get_by_role("button", name="Relancer", exact=True).click()
        page.get_by_text("relancé : il repart au début").wait_for()
        page.get_by_text("Relance manuelle").first.wait_for()
        page.locator(".timeline li").last.scroll_into_view_if_needed()
        page.screenshot(path=OUT / f"relance-journal-{name}.png")

        # #82 on the review screen: the refusal, then the reason.
        rid = ids[f"parcelle-{name}"]
        page.goto(f"{BASE}/app/revue/{rid}")
        bloc = page.get_by_role("group", name="Référence cadastrale")
        choix = bloc.get_by_role("radio", name="Garder la référence et mémoriser")
        choix.wait_for()
        page.wait_for_function("() => !document.querySelector('input[type=radio]').disabled")
        choix.check()
        page.get_by_role("button", name="Enregistrer la décision").click()
        page.get_by_role("button", name="Confirmer quand même").wait_for()
        page.get_by_label("Motif de la confirmation (journalisé)").fill("parcelle renumérotée")
        page.get_by_role("button", name="Confirmer quand même").scroll_into_view_if_needed()
        page.screenshot(path=OUT / f"alias-cadastre-confirmation-{name}.png")
        page.close()
    browser.close()
