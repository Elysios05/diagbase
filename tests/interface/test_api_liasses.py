"""A bundle (« liasse ») deposited through the API: the deposit result lists every report made
from it, the detail of each report says where it comes from, and the whole bundle can be
downloaded by a reader (issue #114)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from diagbase import models as m
from diagbase.domaines.immobilier.demo.generator import generate
from tests.factories import pdf_bytes


@pytest.fixture(scope="module")
def liasse_de_3(tmp_path_factory: pytest.TempPathFactory) -> tuple[str, bytes, dict[str, Any]]:
    out = tmp_path_factory.mktemp("liasses-api")
    generate(out, n=4, seed=42, n_liasses=8)
    verite = json.loads((out / "verite_liasses.json").read_text(encoding="utf-8"))
    entries = verite["liasses"] if isinstance(verite, dict) else verite
    entry = next(e for e in entries if len(e["diagnostics"]) == 3)
    return entry["fichier"], (out / "liasses" / entry["fichier"]).read_bytes(), entry


def login(client: TestClient, who: str) -> dict[str, str]:
    r = client.post("/api/connexion", json={"login": who, "mot_de_passe": who})
    return {"Authorization": f"Bearer {r.json()['jeton']}"}


def deposer(client: TestClient, nom: str, contenu: bytes) -> dict[str, Any]:
    files = [("fichiers", (nom, contenu, "application/pdf"))]
    r = client.post("/api/rapports", files=files, headers=login(client, "relecteur"))
    assert r.status_code == 200
    (resultat,) = r.json()["resultats"]
    assert isinstance(resultat, dict)
    return resultat


def test_depot_d_une_liasse_liste_ses_rapports(
    client: TestClient, session: Session, liasse_de_3: tuple[str, bytes, dict[str, Any]]
) -> None:
    nom, contenu, entry = liasse_de_3
    res = deposer(client, nom, contenu)

    assert res["action"] == "cree" and res["nb_rapports"] == 3
    assert isinstance(res["liasse_id"], int)
    assert res["rapport_id"] == res["rapport_ids"][0]
    assert [r["id"] for r in res["rapports"]] == res["rapport_ids"]
    attendu = [(d["page_debut"], d["page_fin"]) for d in entry["diagnostics"]]
    assert [(r["page_debut"], r["page_fin"]) for r in res["rapports"]] == attendu
    assert "découpé en 3 diagnostics" in res["message"]
    for rid in res["rapport_ids"]:
        rapport = session.get(m.Rapport, rid)
        assert rapport is not None and rapport.liasse_id == res["liasse_id"]

    # The same bundle again: ignored, still listing its reports.
    session.query(m.Rapport).update({m.Rapport.statut: m.Statut.COMMITTED.value})
    session.commit()
    encore = deposer(client, "copie.pdf", contenu)
    assert encore["action"] == "doublon"
    assert encore["rapport_ids"] == res["rapport_ids"]
    assert encore["liasse_id"] == res["liasse_id"]


def test_detail_et_telechargement_de_la_liasse(
    client: TestClient, liasse_de_3: tuple[str, bytes, dict[str, Any]]
) -> None:
    nom, contenu, entry = liasse_de_3
    res = deposer(client, nom, contenu)
    lect = login(client, "lecteur")
    deuxieme = res["rapports"][1]

    detail = client.get(f"/api/rapports/{deuxieme['id']}", headers=lect).json()
    assert detail["liasse"] == {
        "id": res["liasse_id"],
        "fichier": nom,
        "nb_pages": entry["nb_pages"],
        "page_debut": deuxieme["page_debut"],
        "page_fin": deuxieme["page_fin"],
    }

    r = client.get(f"/api/rapports/{deuxieme['id']}/liasse", headers=lect)
    assert r.status_code == 200
    assert r.headers["content-type"] == "application/pdf"
    assert r.content == contenu
    assert "inline" in r.headers["content-disposition"]


def test_rapport_simple_sans_liasse(client: TestClient) -> None:
    res = deposer(client, "seul.pdf", pdf_bytes("seul"))
    lect = login(client, "lecteur")
    detail = client.get(f"/api/rapports/{res['rapport_id']}", headers=lect).json()
    assert detail["liasse"] is None
    r = client.get(f"/api/rapports/{res['rapport_id']}/liasse", headers=lect)
    assert r.status_code == 404
    assert r.json()["detail"] == f"Le rapport n° {res['rapport_id']} n'est pas issu d'une liasse."


def test_telechargement_liasse_role_lecteur(
    client: TestClient, session: Session, liasse_de_3: tuple[str, bytes, dict[str, Any]]
) -> None:
    nom, contenu, _ = liasse_de_3
    res = deposer(client, nom, contenu)
    url = f"/api/rapports/{res['rapport_id']}/liasse"
    for who in ("lecteur", "relecteur", "admin"):
        assert client.get(url, headers=login(client, who)).status_code == 200, who
    assert (
        client.get("/api/rapports/99999/liasse", headers=login(client, "lecteur")).status_code
        == 404
    )

    # File gone from the disk: a clear 404.
    liasse = session.get(m.Liasse, res["liasse_id"])
    assert liasse is not None
    Path(liasse.chemin_stockage).unlink()
    r = client.get(url, headers=login(client, "lecteur"))
    assert r.status_code == 404
    assert r.json()["detail"] == "Fichier de la liasse introuvable sur le disque."
