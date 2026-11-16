"""Server-rendered pages: roles enforced per page, full review flow through HTML forms."""

from __future__ import annotations

import pytest
from sqlalchemy import select

from diagbase import models as m
from diagbase.db import session_factory
from diagbase.extraction import service as extraction_service
from diagbase.pipeline import workers
from tests.factories import FakeExtraction, add_reference, dpe_payload, pdf_bytes

HTML = {"accept": "text/html"}


@pytest.fixture
def fake(monkeypatch):
    f = FakeExtraction()
    monkeypatch.setattr(extraction_service, "run_extraction", f)
    return f


def login(client, who):
    r = client.post("/connexion", data={"login": who, "mot_de_passe": who}, follow_redirects=False)
    assert r.status_code == 303 and "Bienvenue" in r.headers["location"]


def variant(date):
    p = dpe_payload(date_visite=date)
    p["diagnostiqueur"]["raison_sociale"] = "Diag. Hirondelle"
    return p


def test_pages_publiques_et_roles(client):
    assert client.get("/connexion").status_code == 200
    r = client.get("/", headers=HTML)
    assert r.status_code == 200 and "lecture seule" in r.text
    r = client.get("/revue", headers=HTML, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"].startswith("/connexion")
    login(client, "lecteur")
    r = client.get("/revue", headers=HTML)
    assert r.status_code == 403 and "réservée au rôle « relecteur »" in r.text
    assert client.get("/admin", headers=HTML).status_code == 403
    assert client.get("/api/revue").status_code == 403  # API keeps JSON errors
    assert (
        client.post("/connexion", data={"login": "x", "mot_de_passe": "y"}, follow_redirects=False)
        .headers["location"]
        .startswith("/connexion?erreur")
    )
    r = client.post("/deconnexion", follow_redirects=False)
    assert r.status_code == 303


def test_parcours_depot_revue_alias_recherche_export(client, session, settings, fake):
    add_reference(session)
    login(client, "relecteur")
    for i, mk in enumerate(["w1", "w2", "w3"]):
        fake.queue(mk, variant(f"2024-06-1{i}"))
    files = [
        ("fichiers", (f"{mk}.pdf", pdf_bytes(mk), "application/pdf")) for mk in ("w1", "w2", "w3")
    ]
    r = client.post("/depot", files=files)
    assert r.status_code == 200 and r.text.count("Déposé") >= 3
    workers.run_until_idle(session_factory(), settings)

    r = client.get("/suivi?statut=action")
    assert "À revoir" in r.text and "w1.pdf" in r.text
    assert "<table" in client.get("/suivi", headers={"hx-request": "true"}).text
    r = client.get("/revue")
    assert "Causes les plus fréquentes" in r.text and "Appliquer à 3" in r.text

    r = client.get("/revue/suivant", follow_redirects=False)
    rid = int(r.headers["location"].split("/revue/")[1].split("?")[0])
    page = client.get(f"/revue/{rid}")
    assert "Désaccords avec la référence" in page.text and "Diag. Hirondelle" in page.text
    form = {
        "champ_0": "diagnostiqueur.raison_sociale",
        "ia_0": "Diag. Hirondelle",
        "ref_0": "Diagnostics Hirondelle",
        "choix_0": "reference_alias",
    }
    r = client.post(f"/revue/{rid}", data=form, follow_redirects=False)
    assert r.status_code == 303
    final = client.get(r.headers["location"], follow_redirects=True)
    assert "2 autre(s) rapport(s) corrigé(s)" in final.text
    workers.run_until_idle(session_factory(), settings)
    assert session.scalar(select(m.Alias)).valeur_canonique == "Diagnostics Hirondelle"

    r = client.post("/recherche", data={"question": "DPE à Valbrune"})
    assert r.status_code == 200 and "ligne(s)" in r.text and "Exporter en CSV" in r.text
    req = session.scalars(select(m.RequeteJournal).order_by(m.RequeteJournal.id.desc())).first()
    exp = client.get(f"/recherche/export/{req.id}?format=xlsx")
    assert exp.status_code == 200 and "attachment" in exp.headers["content-disposition"]
    assert "Rejouer" in client.get("/recherche").text
    r = client.post(f"/recherche/rejouer/{req.id}")
    assert "Rejeu du SQL conservé" in r.text
    r = client.post(
        "/recherche/expert", data={"colonne_0": "ville", "operateur_0": "=", "valeur_0": "Valbrune"}
    )
    assert "Mode expert" in r.text
    r = client.post("/recherche", data={"question": "DELETE FROM rapports"})
    assert r.status_code == 200
    assert client.get(f"/rapports/{rid}").status_code == 200
    assert "introuvable" in client.get("/rapports/999", follow_redirects=True).text
    assert client.get("/", headers=HTML).status_code == 200


def test_actions_de_revue_par_formulaire(client, session, settings, fake):
    add_reference(session)
    login(client, "relecteur")
    for i, mk in enumerate(["f1", "f2", "f3", "f4"]):
        fake.queue(mk, variant(f"2024-07-1{i}"))
        client.post("/depot", files={"fichiers": (f"{mk}.pdf", pdf_bytes(mk))})
    workers.run_until_idle(session_factory(), settings)
    ids = [r.id for r in session.scalars(select(m.Rapport).order_by(m.Rapport.id))]

    r = client.post(f"/revue/{ids[0]}/forcer", data={"motif": "court"}, follow_redirects=True)
    assert "abord le verrou de revue" in r.text
    client.get(f"/revue/{ids[0]}")
    r = client.post(
        f"/revue/{ids[0]}/forcer", data={"motif": "validé par téléphone"}, follow_redirects=True
    )
    assert "Validation forcée enregistrée" in r.text
    client.get(f"/revue/{ids[1]}")
    assert (
        "Indiquez le motif"
        in client.post(f"/revue/{ids[1]}/rejeter", data={"motif": ""}, follow_redirects=True).text
    )
    assert (
        "rejeté"
        in client.post(
            f"/revue/{ids[1]}/rejeter", data={"motif": "illisible"}, follow_redirects=True
        ).text
    )
    client.get(f"/revue/{ids[2]}")
    assert "libéré" in client.post(f"/revue/{ids[2]}/liberer", follow_redirects=True).text
    assert "relancé" in client.post(f"/revue/{ids[2]}/relancer", follow_redirects=True).text
    r = client.post(
        "/revue/lot",
        data={
            "champ": "diagnostiqueur.raison_sociale",
            "valeur_ia": "Diag. Hirondelle",
            "valeur_reference": "Diagnostics Hirondelle",
            "choix": "reference",
        },
        follow_redirects=True,
    )
    assert "traité(s) par lot" in r.text
    assert "plus en revue" in client.get(f"/revue/{ids[3]}", follow_redirects=True).text
    assert "vide" in client.get("/revue/suivant", follow_redirects=True).text


def test_verrou_affiche_et_reprise(client, session, settings, fake):
    add_reference(session)
    fake.queue("v1", variant("2024-08-01"))
    login(client, "relecteur")
    client.post("/depot", files={"fichiers": ("v1.pdf", pdf_bytes("v1"))})
    workers.run_until_idle(session_factory(), settings)
    rid = session.scalar(select(m.Rapport.id))
    with session_factory()() as s:
        from diagbase.review.service import acquire_lock

        acquire_lock(s, rid, "collegue", settings)
    page = client.get(f"/revue/{rid}")
    assert "ouvert par collegue" in page.text and "reprendre le verrou" in page.text
    page = client.get(f"/revue/{rid}?reprendre=1")
    assert "reprendre le verrou" not in page.text


def test_administration(client, session, settings, fake):
    add_reference(session)
    login(client, "admin")
    fake.queue("a1", dpe_payload())
    fake.queue("a2", dpe_payload(bien__adresse="12 rue des Tilleul", date_visite="2024-01-05"))
    for mk in ("a1", "a2"):
        client.post("/depot", files={"fichiers": (f"{mk}.pdf", pdf_bytes(mk))})
    workers.run_until_idle(session_factory(), settings)
    page = client.get("/admin")
    assert page.status_code == 200 and "Auto-test" in page.text and "1 groupe(s)" in page.text
    assert (
        "compris entre"
        in client.post("/admin/parametres", data={"seuil_qualite": 5}, follow_redirects=True).text
    )
    assert (
        "60 → 70"
        in client.post("/admin/parametres", data={"seuil_qualite": 70}, follow_redirects=True).text
    )
    biens = [b.id for b in session.scalars(select(m.Bien).order_by(m.Bien.id))]
    r = client.post(
        "/admin/fusionner",
        data={"source_id": biens[1], "cible_id": biens[0]},
        follow_redirects=True,
    )
    assert "fusionné" in r.text
    assert (
        "identiques"
        in client.post(
            "/admin/fusionner", data={"source_id": 1, "cible_id": 1}, follow_redirects=True
        ).text
    )
    r = client.post(
        "/admin/standardiser",
        data={"champ": "bien.ville", "variante": "valbrune", "canonique": "Valbrune"},
        follow_redirects=True,
    )
    assert "Aperçu" in r.text
    r = client.post(
        "/admin/standardiser",
        data={
            "champ": "bien.ville",
            "variante": "Valbrune",
            "canonique": "Valbrune-Centre",
            "appliquer": "1",
        },
        follow_redirects=True,
    )
    assert "standardisée(s)" in r.text
    alias = session.scalar(select(m.Alias))
    assert (
        "Alias supprimé"
        in client.post(f"/admin/alias/{alias.id}/supprimer", follow_redirects=True).text
    )
    assert "introuvable" in client.post("/admin/alias/999/supprimer", follow_redirects=True).text
    assert (
        "dernier administrateur"
        in client.post(
            "/admin/utilisateurs/admin", data={"role": "lecteur"}, follow_redirects=True
        ).text
    )
    assert (
        "rôle relecteur"
        in client.post(
            "/admin/utilisateurs/lecteur", data={"role": "relecteur"}, follow_redirects=True
        ).text
    )
    assert "archivé" in client.post("/admin/archiver", follow_redirects=True).text
