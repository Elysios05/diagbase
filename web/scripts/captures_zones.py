"""Screenshots for issue #105 (390x844 and 1280x800): page of the PDF with the zone of the
chosen value framed, and the fields sorted by confidence, in the review and the detail.

Until #102 (``Rapport.positions``), #103 (locating values) and #104 (confidence) are in main,
the server sends no zone and no confidence: this script fills them in the JSON answers
(Playwright route), with the shape agreed in those issues. Zones are real: the words of each
value are found in the stored PDF with pdfplumber. Levels are a stand-in: a field in
disagreement with the reference is "douteuse", a value found in the document "sure", a value
not found "a_verifier".
Needs a running server with the build and a demo base (see captures.py).
Usage: python web/scripts/captures_zones.py [base_url] [out_dir] [chrome_path]
"""

from __future__ import annotations

import io
import json
import sys
from pathlib import Path
from typing import Any

import pdfplumber
from playwright.sync_api import Page, Route, sync_playwright

from diagbase.quality.libelles import libelle_champ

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


def locate(pdf_bytes: bytes, value: str) -> list[dict[str, float]]:
    """Box of the first run of words equal to ``value`` (case and spaces ignored)."""
    target = value.lower().split()
    if not target:
        return []
    with pdfplumber.open(io.BytesIO(pdf_bytes)) as pdf:
        for n, pg in enumerate(pdf.pages, start=1):
            words = pg.extract_words()
            texts = [w["text"].lower() for w in words]
            for i in range(len(words) - len(target) + 1):
                if texts[i : i + len(target)] == target:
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


def fake_fields(pdf_bytes: bytes, champs: dict[str, Any], desaccords: set[str]) -> dict[str, Any]:
    positions: dict[str, Any] = {}
    confiances: dict[str, Any] = {}
    for champ, valeur in champs.items():
        if valeur is None or champ == "type_diagnostic" or isinstance(valeur, list | dict | bool):
            continue
        zones = locate(pdf_bytes, str(valeur))
        if zones:
            positions[champ] = zones
        if champ in desaccords:
            niveau, raisons = "douteuse", ["En désaccord avec la base de référence."]
        elif zones:
            niveau, raisons = "sure", []
        else:
            niveau, raisons = "a_verifier", ["Valeur non retrouvée telle quelle dans le document."]
        libelle = libelle_champ(champ)
        confiances[champ] = {
            "niveau": niveau,
            "raisons": raisons,
            "libelle": libelle[:1].upper() + libelle[1:],
            "valeur": valeur,
        }
    return {"positions": positions, "confiances": confiances}


def review_report(page: Page) -> int:
    r = page.request.get(f"{BASE}/api/rapports?statut=REVIEW_REQUIRED&limite=300")
    return next(x["id"] for x in r.json()["rapports"] if x["format"] == "pdf")


def install(page: Page, rid: int) -> None:
    pdf = page.request.get(f"{BASE}/api/rapports/{rid}/document").body()
    ecran = page.request.get(f"{BASE}/api/revue/{rid}").json()
    champs = {c["champ"]: c["valeur"] for c in ecran["champs"]}
    ajout = fake_fields(pdf, champs, {d["champ"] for d in ecran["desaccords"]})

    def patch(route: Route) -> None:
        response = route.fetch()
        body = response.json()
        body.update(ajout)
        route.fulfill(response=response, body=json.dumps(body))

    page.route(f"{BASE}/api/revue/{rid}", patch)
    page.route(f"{BASE}/api/rapports/{rid}", patch)


OUT.mkdir(parents=True, exist_ok=True)
with sync_playwright() as p:
    browser = p.chromium.launch(executable_path=CHROME)
    for name, (width, height) in SIZES.items():
        context = browser.new_context(viewport={"width": width, "height": height})
        page = context.new_page()
        login(page, "relecteur")
        rid = review_report(page)
        install(page, rid)

        # Review: the list from the most doubtful field, the page beside (below on a phone).
        page.goto(f"{BASE}/app/revue/{rid}")
        page.get_by_role("img", name="Page 1 du document").wait_for()
        page.wait_for_load_state("networkidle")
        page.screenshot(path=OUT / f"zones-revue-{name}.png")

        # A click on the doubtful field frames its zone on its page.
        liste = page.get_by_role("region", name="Confiance par champ")
        liste.get_by_role("button").first.click()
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
