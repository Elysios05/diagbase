"""Screenshots for issue #105 (390x844 and 1280x800): page of the PDF with the zone of the
chosen value framed, and the fields sorted by confidence, in the review and the detail.

Until #103 (locating values) is in main, the demo stores no ``Rapport.positions``: this script
fills them for the captured report, straight in the base, by finding the words of each value in
the stored PDF with pdfplumber (a simple stand-in for #103). Confidence levels are the real
ones (``quality.confiance``, #104), computed by the server from those positions.
Needs a running server with the build and a demo base (see captures.py), and the same
``DIAGBASE_DATABASE_URL`` as the server.
Usage: python web/scripts/captures_zones.py [base_url] [out_dir] [chrome_path]
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

import pdfplumber
from playwright.sync_api import Page, sync_playwright

from diagbase import models as m
from diagbase.db import session_factory
from diagbase.quality.confiance import champs_valeurs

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


def locate(pdf: Any, value: str) -> list[dict[str, float]]:
    """Box of the first run of words equal to ``value`` (case ignored), else nothing."""
    target = value.lower().split()
    if not target:
        return []
    for n, pg in enumerate(pdf.pages, start=1):
        words = pg.extract_words()
        texts = [w["text"].lower().strip(".,;:") for w in words]
        for i in range(len(words) - len(target) + 1):
            if texts[i : i + len(target)] == [t.strip(".,;:") for t in target]:
                run = words[i : i + len(target)]
                return [
                    {
                        "page": n,
                        "x0": min(w["x0"] for w in run),
                        "top": min(w["top"] for w in run),
                        "x1": max(w["x1"] for w in run),
                        "bottom": max(w["bottom"] for w in run),
                        "largeur_page": float(pg.width),
                        "hauteur_page": float(pg.height),
                    }
                ]
    return []


def review_report() -> int:
    """First PDF report under review; its positions are filled if missing."""
    with session_factory()() as session:
        rapports = session.query(m.Rapport).filter_by(statut=m.Statut.REVIEW_REQUIRED)
        r = next(x for x in rapports.order_by(m.Rapport.id) if x.chemin_stockage.endswith(".pdf"))
        if r.positions is None:
            positions: dict[str, Any] = {}
            with pdfplumber.open(r.chemin_stockage) as pdf:
                for champ, valeur in champs_valeurs(r.json_extrait or {}).items():
                    if isinstance(valeur, dict):
                        valeur = valeur.get("valeur")
                    if isinstance(valeur, float):
                        valeur = f"{valeur:g}".replace(".", ",")
                    zones = locate(pdf, str(valeur))
                    if zones:
                        positions[champ] = zones
            r.positions = positions
            session.commit()
        return r.id


OUT.mkdir(parents=True, exist_ok=True)
with sync_playwright() as p:
    browser = p.chromium.launch(executable_path=CHROME)
    for name, (width, height) in SIZES.items():
        context = browser.new_context(viewport={"width": width, "height": height})
        page = context.new_page()
        login(page, "relecteur")
        rid = review_report()

        # Review: the list from the most doubtful field, the page beside (below on a phone).
        page.goto(f"{BASE}/app/revue/{rid}")
        page.get_by_role("img", name="Page 1 du document").wait_for()
        page.wait_for_load_state("networkidle")
        page.screenshot(path=OUT / f"zones-revue-{name}.png")

        # A click on the most doubtful field found in the document frames its zone.
        liste = page.get_by_role("region", name="Confiance par champ")
        liste.get_by_role("button").filter(
            has_not_text="Non retrouvé dans le document"
        ).first.click()
        page.locator(".zone").first.wait_for()
        page.wait_for_timeout(600)  # smooth scroll
        page.screenshot(path=OUT / f"zones-revue-choix-{name}.png")

        # A field that was not found: said in words, nothing framed.
        manquant = liste.get_by_role("button", name="Non retrouvé dans le document")
        if manquant.count() > 0:
            manquant.first.click()
            page.locator(".page-choisi").scroll_into_view_if_needed()
            page.screenshot(path=OUT / f"zones-revue-absent-{name}.png")

        # Detail: the same list and page.
        page.goto(f"{BASE}/app/rapports/{rid}")
        page.get_by_role("heading", name="Document", exact=True).wait_for()
        page.get_by_role("button", name="Sûre").first.click()
        page.locator(".zone").first.wait_for()
        page.wait_for_timeout(600)
        page.screenshot(path=OUT / f"zones-detail-{name}.png")
        context.close()
    browser.close()
