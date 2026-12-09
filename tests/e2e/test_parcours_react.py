"""End-to-end browser test of the React interface served under ``/app/`` (Playwright).

Path: login → deposit → follow-up → report detail → review (decision with alias and propagation,
then the side actions: release, reject, re-extract, force) → question in French → export.
A second test covers the administration screen: access refused to a reviewer, duplicate
properties (preview then confirmed merge), standardisation (preview then apply) and accounts
(creation, role change). Run with ``pytest -m e2e tests/e2e``.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from playwright.sync_api import Page, expect
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from diagbase import models as m
from diagbase.normalisation import cle_identite_bien, normalize_address

from .conftest import auto_confirm, shot

pytestmark = pytest.mark.e2e

SLOW_MS = 120_000  # extraction runs in a background worker: allow it time


def _by_error(verite: list[dict], *, alias: bool) -> list[dict]:
    """Text reports with only the cabinet-name alias (``alias``) or only a bad reference name."""
    if alias:
        return [
            e
            for e in verite
            if not e["scanne"]
            and e["erreurs"] == ["alias_raison_sociale"]
            and not e["fautes_reference"]
        ]
    return [
        e
        for e in verite
        if not e["scanne"] and not e["erreurs"] and e["fautes_reference"] == ["raison_sociale"]
    ]


def _open_from_queue(page: Page, app: str, fichier: str) -> None:
    page.goto(app + "/revue")
    # The queue refreshes itself right after loading: a click during the swap is lost (issue #97).
    # Wait until the queue has finished loading, then click.
    page.wait_for_load_state("networkidle")
    page.get_by_role("link", name=fichier, exact=True).click()
    expect(page.get_by_role("button", name="Libérer sans décider")).to_be_enabled(timeout=15_000)


def test_parcours_react(server, new_page, demo) -> None:
    out, verite = demo
    app = server + "/app"
    alias = _by_error(verite, alias=True)[:3]
    others = _by_error(verite, alias=False)[:3]
    assert len(alias) == 3 and len(others) == 3
    a_rejeter, a_relancer, a_forcer = (e["fichier"] for e in others)
    choisis = alias + others

    page = new_page(accept_downloads=True)
    confirms = auto_confirm(page)

    # 1. Login: a wrong password is explained, the right one opens the home page (dashboard).
    page.goto(app + "/connexion")
    page.get_by_label("Identifiant").fill("relecteur")
    page.get_by_label("Mot de passe").fill("pas-le-bon")
    page.get_by_role("button", name="Se connecter").click()
    expect(page.get_by_role("alert")).to_be_visible()
    page.get_by_label("Mot de passe").fill("relecteur")
    page.get_by_role("button", name="Se connecter").click()
    expect(page).to_have_url(re.compile(r"/app/tableau-de-bord$"))
    nav = page.get_by_role("navigation", name="Navigation principale")
    expect(nav.get_by_role("link", name="Revue")).to_be_visible()
    shot(page, "react-1-connexion")

    # 2. Deposit through the UI: one line per file, all accepted.
    nav.get_by_role("link", name="Dépôt").click()
    page.locator("input[type=file]").set_input_files(
        [str(out / "pdf" / e["fichier"]) for e in choisis]
    )
    page.get_by_role("button", name="Déposer les 6 fichiers").click()
    expect(page.get_by_text("Terminé : 6 fichier(s) traité(s).")).to_be_visible(timeout=SLOW_MS)
    results = page.get_by_label("Résultat du dépôt")
    expect(results.locator(".badge", has_text="Déposé")).to_have_count(6)
    shot(page, "react-2-depot")

    # 3. Follow-up: the worker extracts and the six reports end up "À revoir".
    page.get_by_role("link", name="Suivre la file").click()
    page.get_by_role("button", name=re.compile(r"^À revoir")).click()
    expect(page).to_have_url(re.compile(r"statut=REVIEW_REQUIRED"))
    expect(page.locator("table.data tbody tr")).to_have_count(6, timeout=SLOW_MS)
    shot(page, "react-3-suivi")

    # 4. Detail of one report: score explained and journal.
    page.wait_for_load_state("networkidle")  # the list refreshes itself: do not click mid-swap
    page.get_by_role("link", name=alias[0]["fichier"], exact=True).click()
    expect(page.get_by_role("heading", level=1, name=alias[0]["fichier"])).to_be_visible()
    for titre in ("Score qualité expliqué", "Journal"):
        expect(page.get_by_role("heading", name=titre)).to_be_visible()
    shot(page, "react-4-detail")

    # 5. Review. Opening a report then releasing it brings back the queue.
    nav.get_by_role("link", name="Revue").click()
    expect(page.get_by_role("heading", level=1, name=re.compile("File de revue"))).to_be_visible()
    expect(page.get_by_text("Causes les plus fréquentes")).to_be_visible()
    page.get_by_role("button", name="Commencer la revue").click()
    expect(page).to_have_url(re.compile(r"/app/revue/\d+$"))
    page.get_by_role("button", name="Libérer sans décider").click()
    expect(page).to_have_url(re.compile(r"/app/revue$"))

    # The queue starts with the decision that fixes the most reports: the cabinet alias.
    page.get_by_role("button", name="Commencer la revue").click()
    desaccords = page.locator("fieldset.desaccord")
    expect(desaccords.first).to_be_visible()
    assert "Diag. Hirondelle" in desaccords.first.inner_text()
    save = page.get_by_role("button", name="Enregistrer la décision")
    expect(save).to_be_disabled()  # nothing chosen yet
    for fieldset in desaccords.all():
        fieldset.get_by_label(re.compile("mémoriser la variante")).check()
    expect(save).to_be_enabled()
    shot(page, "react-5-revue")
    save.click()

    # 6. Propagation: the same decision fixed the two other reports of the cabinet.
    expect(page.locator(".resultat")).to_contain_text("2 autre(s) rapport(s) corrigé(s)")
    expect(page.locator(".resultat")).to_contain_text("Variante(s) mémorisée(s)")
    shot(page, "react-6-propagation")
    page.goto(app + "/suivi?statut=COMMITTED")
    expect(page.locator("table.data tbody tr")).to_have_count(3, timeout=SLOW_MS)

    # 7. Side actions on the three other reports (they need the review lock).
    _open_from_queue(page, app, a_rejeter)
    page.get_by_text("Rejeter le rapport", exact=True).click()
    page.get_by_label("Motif du rejet").fill("document illisible (e2e)")
    page.get_by_role("button", name="Rejeter ce rapport").click()
    expect(page.locator(".resultat")).to_contain_text("rejeté")

    _open_from_queue(page, app, a_relancer)
    page.get_by_role("button", name="Relancer l'extraction").click()
    expect(page.locator(".resultat")).to_contain_text("relancé en extraction")

    _open_from_queue(page, app, a_forcer)
    page.get_by_text("Forcer la validation", exact=True).click()
    page.get_by_label(re.compile("Motif")).first.fill("vérifié à la main (e2e)")
    page.get_by_role("button", name="Valider malgré le score").click()
    expect(page.locator(".resultat")).to_be_visible()
    shot(page, "react-7-actions")
    assert len(confirms()) == 3  # each side action asked for a confirmation

    # The follow-up reflects the actions: one rejected report.
    page.goto(app + "/suivi?statut=REJECTED")
    expect(page.get_by_role("link", name=a_rejeter, exact=True)).to_be_visible(timeout=SLOW_MS)

    # 8. Question in French, answer with the SQL, then both exports.
    ville = alias[0]["canonique"]["bien"]["ville"]
    page.goto(app + "/questions")
    champ = page.get_by_label("Votre question")
    champ.fill(f"Diagnostics à {ville}")
    # The field offers suggestions once the server answers (timing varies): the drop-down
    # covers the submit button. Leaving the field closes it for good (until the next typing).
    champ.blur()
    expect(page.get_by_role("listbox", name="Suggestions")).to_have_count(0)
    page.get_by_role("button", name="Poser la question").click()
    answer = page.get_by_label("Réponse")
    expect(answer).to_contain_text(ville)
    expect(answer.locator("table tbody tr").first).to_be_visible()
    shot(page, "react-8-question")
    with page.expect_download() as csv:
        page.get_by_role("button", name="Exporter en CSV").click()
    text = Path(csv.value.path()).read_text(encoding="utf-8-sig")
    assert text.startswith("# question : ") and "Diagnostics Hirondelle" in text
    with page.expect_download() as xlsx:
        page.get_by_role("button", name="Exporter en Excel").click()
    assert xlsx.value.suggested_filename.endswith(".xlsx")

    # The question is in the history and can be replayed with the same SQL.
    page.get_by_role("button", name=re.compile("Rejouer le même SQL")).first.click()
    expect(answer).to_contain_text(ville)

    # 9. Narrow screen (phone): the follow-up stays usable.
    page.set_viewport_size({"width": 390, "height": 844})
    page.goto(app + "/suivi")
    expect(page.get_by_role("heading", level=1, name="Suivi des rapports")).to_be_visible()
    shot(page, "react-9-mobile")
    page.close()


def _seed_biens(var: Path) -> None:
    """Synthetic properties the demo does not contain: a duplicate pair (the second one has a
    typo and fills a gap of the first) and two with a variant spelling of the same city."""
    rows = [
        ("12 rue des Tilleuls", "69003", "Lyon", 1975, None),
        ("12 rue des Tilleul", "69003", "Lyon", None, 61.5),
        ("3 allée des Pins", "42000", "St-Etienne e2e", None, None),
        ("8 impasse du Lac", "42100", "ST ETIENNE E2E", None, None),
    ]
    engine = create_engine(f"sqlite:///{var / 'e2e.db'}")
    with Session(engine) as s:
        for adresse, cp, ville, annee, surface in rows:
            s.add(
                m.Bien(
                    adresse=adresse,
                    adresse_normalisee=normalize_address(adresse, cp),
                    code_postal=cp,
                    ville=ville,
                    annee_construction=annee,
                    surface=surface,
                    cle_identite=cle_identite_bien(adresse, cp, None),
                )
            )
        s.commit()
    engine.dispose()


def _login(page: Page, app: str, login: str) -> None:
    page.goto(app + "/connexion")
    page.get_by_label("Identifiant").fill(login)
    page.get_by_label("Mot de passe").fill(login)
    page.get_by_role("button", name="Se connecter").click()
    expect(page).to_have_url(re.compile(r"/app/tableau-de-bord$"))


def test_administration_react(server, new_page, var_dir) -> None:
    app = server + "/app"
    _seed_biens(var_dir)

    # 1. A reviewer does not see the link, gets a refusal on the page and on the API.
    page = new_page()
    _login(page, app, "relecteur")
    nav = page.get_by_role("navigation", name="Navigation principale")
    expect(nav.get_by_role("link", name="Revue")).to_be_visible()
    expect(nav.get_by_role("link", name="Administration")).to_have_count(0)
    page.goto(app + "/admin")
    expect(page.get_by_role("alert")).to_contain_text("réservée aux administrateurs")
    assert page.request.get(server + "/api/admin/doublons").status == 403
    shot(page, "react-10-admin-refuse")
    page.close()

    # 2. The administrator opens the screen.
    page = new_page()
    confirms = auto_confirm(page)
    _login(page, app, "admin")
    page.get_by_role("navigation", name="Navigation principale").get_by_role(
        "link", name="Administration"
    ).click()
    expect(page.get_by_role("heading", level=1, name="Administration")).to_be_visible()

    # 3. Duplicates: preview of the merge (nothing changes), cancel, preview again, confirm.
    groupe = page.locator(".dupgroup", has_text="rue des Tilleul")
    expect(groupe).to_have_count(1)
    groupe.get_by_role("button", name="Voir l'aperçu").click()
    apercu = groupe.get_by_label("Aperçu de la fusion")
    expect(apercu).to_contain_text("sera fusionné dans le n°")
    expect(apercu.locator("tr.change")).to_have_count(1)  # the kept one gains the surface
    expect(apercu.locator("tr.change")).to_contain_text("complété")
    shot(page, "react-11-admin-apercu-fusion")
    apercu.get_by_role("button", name="Annuler").click()
    expect(apercu).to_have_count(0)
    assert confirms() == []  # a preview never asks for confirmation
    groupe.get_by_role("button", name="Voir l'aperçu").click()
    apercu.get_by_role("button", name="Confirmer la fusion").click()
    assert len(confirms()) == 1
    expect(page.locator("#doublons .flash-ok")).to_contain_text("Fusion faite")
    expect(page.locator(".dupgroup", has_text="rue des Tilleul")).to_have_count(0)
    shot(page, "react-12-admin-fusion")

    # 4. Standardisation: the preview counts the rows, applying changes them.
    standard = page.locator("#standardisation")
    standard.get_by_label("Champ").select_option(label="Ville")
    standard.get_by_label("Écriture à remplacer").fill("st etienne e2e")
    standard.get_by_label("Écriture retenue").fill("Saint-Étienne")
    standard.get_by_role("button", name="Prévisualiser").click()
    expect(standard.locator(".flash-ok")).to_contain_text("2 ligne(s) seraient modifiées")
    shot(page, "react-13-admin-standardisation")
    standard.get_by_role("button", name="Appliquer à 2 ligne(s)").click()
    assert len(confirms()) == 2
    expect(standard.locator(".flash-ok")).to_contain_text("2 ligne(s) standardisée(s)")
    standard.get_by_role("button", name="Prévisualiser").click()  # nothing left to replace
    expect(standard.locator(".flash-ok")).to_contain_text("0 ligne(s) seraient modifiées")

    # 5. Accounts: create one, then change its role.
    comptes = page.locator("#comptes")
    comptes.get_by_text("Créer un compte", exact=True).click()
    comptes.get_by_label("Identifiant", exact=True).fill("e2e.camille")
    comptes.get_by_label("Nom", exact=True).fill("Camille Essai")
    comptes.get_by_label("Mot de passe provisoire", exact=True).fill("provisoire-e2e-1")
    comptes.get_by_role("button", name="Créer le compte").click()
    expect(comptes.locator(".flash-ok")).to_contain_text("« e2e.camille » créé")
    expect(comptes.get_by_role("cell", name=re.compile("Camille Essai"))).to_be_visible()
    comptes.get_by_label("Rôle de e2e.camille").select_option(label="Relecteur")
    comptes.get_by_role("row", name=re.compile("e2e.camille")).get_by_role(
        "button", name="Changer"
    ).click()
    expect(comptes.locator(".flash-ok")).to_contain_text("e2e.camille a maintenant le rôle")
    expect(comptes.get_by_label("Rôle de e2e.camille")).to_have_value("relecteur")
    shot(page, "react-14-admin-comptes")
    page.close()
