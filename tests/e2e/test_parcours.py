"""End-to-end browser test (Playwright): deposit → extraction → review with alias →
propagation → question in French → export. Run with ``pytest -m e2e tests/e2e``."""

from __future__ import annotations

import time
from pathlib import Path

import pytest

from .conftest import shot

pytestmark = pytest.mark.e2e


def test_parcours_complet(server, browser, demo) -> None:
    out, verite = demo
    # Three text reports of the cabinet that always misspells its own name, and nothing else wrong.
    choisis = [
        e
        for e in verite
        if not e["scanne"]
        and e["erreurs"] == ["alias_raison_sociale"]
        and not e["fautes_reference"]
    ][:3]
    assert len(choisis) == 3
    page = browser.new_page(viewport={"width": 1400, "height": 900}, accept_downloads=True)

    # Login as reviewer.
    page.goto(server + "/connexion")
    page.fill("input[name=login]", "relecteur")
    page.fill("input[name=mot_de_passe]", "relecteur")
    page.click("form[action='/connexion'] button")
    page.wait_for_selector("text=Bienvenue")

    # 1. Deposit through the UI.
    page.goto(server + "/depot")
    page.set_input_files("input[name=fichiers]", [str(out / "pdf" / e["fichier"]) for e in choisis])
    page.click("text=Déposer les fichiers")
    page.wait_for_selector("text=Résultat du dépôt")
    assert page.locator(".res-cree").count() == 3
    shot(page, "1-depot")

    # 2. Extraction by the background worker: the three reports end up in review.
    deadline = time.time() + 120
    while time.time() < deadline:
        page.goto(server + "/suivi?statut=REVIEW_REQUIRED")
        if (
            page.locator("table.data tbody tr a[href^='/rapports/']").count() >= 6
        ):  # 3 rows × 2 links
            break
        time.sleep(1)
    else:
        pytest.fail("les rapports ne sont pas arrivés en revue")
    shot(page, "2-suivi")

    # 3. Review: keep the reference and memorise the variant.
    page.goto(server + "/revue")
    assert page.locator("text=Causes les plus fréquentes").is_visible()
    page.click("text=Commencer la revue")
    page.wait_for_selector("fieldset.desaccord")
    assert "Diag. Hirondelle" in page.locator("fieldset.desaccord").first.inner_text()
    for fs in page.locator("fieldset.desaccord").all():
        fs.locator("input[value=reference_alias]").check()
    shot(page, "3-revue")
    page.click("text=Enregistrer et passer au suivant")

    # 4. Propagation: the two other reports are fixed by the alias.
    flash = page.locator(".flash-info").first
    flash.wait_for()
    assert "2 autre(s) rapport(s) corrigé(s)" in flash.inner_text()
    shot(page, "4-propagation")
    deadline = time.time() + 60
    while time.time() < deadline:
        page.goto(server + "/suivi?statut=COMMITTED")
        if page.locator("table.data tbody tr a[href^='/rapports/']").count() >= 6:
            break
        time.sleep(1)
    else:
        pytest.fail("les rapports n'ont pas été versés après propagation")

    # 5. Question in French.
    e0 = choisis[0]["canonique"]
    ville = e0["bien"]["ville"]
    question = f"Diagnostics à {ville}"
    page.goto(server + "/recherche")
    page.fill("#question", question)
    page.click("text=Poser la question")
    page.wait_for_selector(".answer")
    assert ville in page.locator(".answer").inner_text()
    assert page.locator("table.results tbody tr").count() >= 1
    shot(page, "5-question")

    # 6. Export.
    with page.expect_download() as dl:
        page.click("text=Exporter en CSV")
    content = Path(dl.value.path()).read_text(encoding="utf-8-sig")
    assert content.startswith("# question : ") and "Diagnostics Hirondelle" in content
    with page.expect_download() as dl2:
        page.click("text=Exporter en Excel")
    assert dl2.value.suggested_filename.endswith(".xlsx")
    page.close()
