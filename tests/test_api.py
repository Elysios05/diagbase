from __future__ import annotations

import pytest

from diagbase.db import session_factory
from diagbase.extraction import service as extraction_service
from diagbase.pipeline import workers
from tests.factories import FakeExtraction, add_reference, dpe_payload, pdf_bytes


@pytest.fixture
def fake(monkeypatch):
    f = FakeExtraction()
    monkeypatch.setattr(extraction_service, "run_extraction", f)
    return f


def login(client, who):
    r = client.post("/api/connexion", json={"login": who, "mot_de_passe": who})
    return {"Authorization": f"Bearer {r.json()['jeton']}"}


def run(settings):
    workers.run_until_idle(session_factory(), settings)


def test_parcours_depot_revue_alias(client, session, settings, fake):
    add_reference(session)
    rel = login(client, "relecteur")
    for i, mk in enumerate(["a1", "a2"]):
        p = dpe_payload(date_visite=f"2024-02-{10 + i}")
        p["diagnostiqueur"]["raison_sociale"] = "Diag. Hirondelle"
        fake.queue(mk, p)
    files = [("fichiers", (f"{mk}.pdf", pdf_bytes(mk), "application/pdf")) for mk in ("a1", "a2")]
    files.append(("fichiers", ("x.pdf", b"nope", "application/pdf")))
    r = client.post("/api/rapports", files=files, headers=rel)
    actions = [x["action"] for x in r.json()["resultats"]]
    assert actions == ["cree", "cree", "refuse"]
    run(settings)

    lst = client.get("/api/rapports", headers=rel).json()
    assert lst["compteurs"]["REVIEW_REQUIRED"] == 2
    queue = client.get("/api/revue", headers=rel).json()["rapports"]
    rid = queue[0]["id"]
    screen = client.get(f"/api/revue/{rid}", headers=rel).json()
    d = screen["desaccords"][0]
    # Decision without lock -> 409.
    body = {
        "decisions": [
            {
                "champ": d["champ"],
                "choix": "reference_alias",
                "valeur_ia": d["valeur_ia"],
                "valeur_reference": d["valeur_reference"],
            }
        ]
    }
    assert client.post(f"/api/revue/{rid}/decisions", json=body, headers=rel).status_code == 409
    assert client.post(f"/api/revue/{rid}/verrou", headers=rel).status_code == 200
    adm = login(client, "admin")
    assert client.post(f"/api/revue/{rid}/verrou", headers=adm).status_code == 409
    res = client.post(f"/api/revue/{rid}/decisions", json=body, headers=rel).json()
    assert res["autres_corriges"] == 1 and "1 autre(s) rapport(s) corrigé(s)" in res["message"]
    run(settings)
    lst = client.get("/api/rapports", headers=rel).json()
    assert lst["compteurs"]["COMMITTED"] == 2

    det = client.get(f"/api/rapports/{rid}", headers=rel).json()
    assert det["journal"][-1]["transition"] == "VALIDATED → COMMITTED"
    assert client.get(f"/api/rapports/{rid}/pdf", headers=rel).status_code == 200
    assert "texte" in client.get(f"/api/rapports/{rid}/texte", headers=rel).json()
    assert client.get("/api/rapports/999", headers=rel).status_code == 404
    assert client.get("/api/revue/999", headers=rel).status_code == 404

    tb = client.get("/api/tableau-de-bord").json()
    assert tb["volumes"]["COMMITTED"] == 2 and tb["alias"]["nombre"] == 1
    assert tb["taux_validation_auto"] == 0.5 and tb["seuil_qualite"] == 60
    al = client.get("/api/admin/alias", headers=adm).json()["alias"]
    assert al[0]["canonique"] == "Diagnostics Hirondelle"
    assert client.delete(f"/api/admin/alias/{al[0]['id']}", headers=adm).status_code == 200
    assert client.delete("/api/admin/alias/999", headers=adm).status_code == 404
    j = client.get("/api/admin/journal", params={"rapport_id": rid}, headers=adm).json()
    assert j["entrees"]


def test_relancer_rejeter_et_verrou(client, session, settings, fake):
    add_reference(session)
    rel = login(client, "relecteur")
    fake.queue("b1", "invalide")
    fake.queue("b2", "invalide")
    for mk in ("b1", "b2"):
        client.post("/api/rapports", files={"fichiers": (f"{mk}.pdf", pdf_bytes(mk))}, headers=rel)
    run(settings)
    ids = [r["id"] for r in client.get("/api/revue", headers=rel).json()["rapports"]]
    assert (
        client.post(
            f"/api/revue/{ids[0]}/rejeter", json={"motif": "illisible"}, headers=rel
        ).json()["statut"]
        == "REJECTED"
    )
    assert (
        client.post(
            f"/api/revue/{ids[0]}/rejeter", json={"motif": "illisible"}, headers=rel
        ).status_code
        == 400
    )
    assert (
        client.post(f"/api/revue/{ids[1]}/relancer", headers=rel).json()["statut"] == "DISCOVERED"
    )
    assert client.post(f"/api/revue/{ids[1]}/relancer", headers=rel).status_code == 400
    assert client.delete(f"/api/revue/{ids[1]}/verrou", headers=rel).status_code == 200


def test_admin_exploitation(client, session, settings, fake):
    add_reference(session)
    adm = login(client, "admin")
    fake.queue("c1", dpe_payload())
    fake.queue("c2", dpe_payload(bien__adresse="12 rue des Tilleul", date_visite="2024-01-05"))
    for mk in ("c1", "c2"):
        client.post("/api/rapports", files={"fichiers": (f"{mk}.pdf", pdf_bytes(mk))}, headers=adm)
    run(settings)
    auto = client.get("/api/admin/autotest", headers=adm).json()
    names = {c["controle"]: c["ok"] for c in auto["controles"]}
    assert names["Poids du moteur qualité"] and names["Base de données"]
    dup = client.get("/api/admin/doublons", headers=adm).json()
    assert dup["nb_groupes"] == 1
    a, b = dup["groupes"][0]
    res = client.post(
        "/api/admin/biens/fusionner", json={"source_id": b["id"], "cible_id": a["id"]}, headers=adm
    ).json()
    assert res["groupes_avant"] == 1 and res["groupes_apres"] == 0 and res["deplaces"] == 1
    assert (
        client.post(
            "/api/admin/biens/fusionner", json={"source_id": 1, "cible_id": 1}, headers=adm
        ).status_code
        == 400
    )
    prev = client.post(
        "/api/admin/standardiser",
        json={"champ": "bien.ville", "variante": "valbrune", "canonique": "VALBRUNE"},
        headers=adm,
    ).json()
    assert prev == {"champ": "bien.ville", "lignes_concernees": 1, "applique": False}
    done = client.post(
        "/api/admin/standardiser",
        json={
            "champ": "bien.ville",
            "variante": "Valbrune",
            "canonique": "Valbrune (commune)",
            "appliquer": True,
        },
        headers=adm,
    ).json()
    assert done["applique"] and done["lignes_concernees"] == 1
    assert (
        client.post(
            "/api/admin/standardiser",
            json={"champ": "x", "variante": "a", "canonique": "b"},
            headers=adm,
        ).status_code
        == 400
    )
    assert (
        client.put("/api/admin/parametres", json={"seuil_qualite": 75}, headers=adm).status_code
        == 200
    )
    assert client.get("/api/admin/parametres", headers=adm).json()["seuil_qualite"] == 75
    assert (
        client.put("/api/admin/parametres", json={"seuil_qualite": 120}, headers=adm).status_code
        == 400
    )
    assert client.post("/api/admin/archiver", headers=adm).json()["archives"] == 2
    bk = client.get("/api/admin/sauvegarde", headers=adm)
    assert bk.status_code == 200 and "attachment" in bk.headers["content-disposition"]
    assert "rapports" in bk.json()["tables"]
    settings.reference_dir.mkdir(parents=True, exist_ok=True)
    (settings.reference_dir / "biens.csv").write_text(
        "ref_bien,adresse,code_postal,ville,type_bien,annee_construction,surface_m2,lot,"
        "reference_cadastrale\n",
        encoding="utf-8",
    )
    assert client.post("/api/admin/reference/recharger", headers=adm).json()["biens"] == 0
