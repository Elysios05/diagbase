"""React interface served under /app/ and the typed JSON routes it relies on."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient


@pytest.fixture
def dist(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A fake Vite build: index.html plus one hashed asset."""
    root = tmp_path / "dist"
    (root / "assets").mkdir(parents=True)
    (root / "index.html").write_text("<!doctype html><div id='root'></div>", encoding="utf-8")
    (root / "assets" / "index-abc.js").write_text("console.log('ok')", encoding="utf-8")
    (tmp_path / "secret.txt").write_text("hors du build", encoding="utf-8")
    monkeypatch.setenv("DIAGBASE_WEB_DIST", str(root))
    return root


def test_sert_index_et_les_fichiers_du_build(client: TestClient, dist: Path) -> None:
    r = client.get("/app/")
    assert r.status_code == 200
    assert "id='root'" in r.text
    assert r.headers["cache-control"] == "no-cache"
    asset = client.get("/app/assets/index-abc.js")
    assert asset.status_code == 200 and "console.log" in asset.text


def test_une_route_react_renvoie_index(client: TestClient, dist: Path) -> None:
    for path in ("/app", "/app/suivi", "/app/connexion?x=1"):
        r = client.get(path)
        assert r.status_code == 200, path
        assert "id='root'" in r.text


def test_ne_sort_jamais_du_dossier_de_build(client: TestClient, dist: Path) -> None:
    r = client.get("/app/..%2Fsecret.txt")
    assert r.status_code == 200
    assert "hors du build" not in r.text


def test_message_clair_si_le_build_manque(
    client: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("DIAGBASE_WEB_DIST", str(tmp_path / "absent"))
    r = client.get("/app/suivi", headers={"accept": "application/json"})
    assert r.status_code == 404
    assert "npm run build" in r.json()["detail"]


def test_la_racine_ouvre_l_application_react(client: TestClient, dist: Path) -> None:
    r = client.get("/", follow_redirects=False)
    assert r.status_code == 307
    assert r.headers["location"] == "/app/"
    assert client.get("/").status_code == 200  # index.html of the build


@pytest.mark.parametrize("ancienne", ["/connexion", "/suivi", "/compte", "/static/htmx.min.js"])
def test_plus_aucune_page_htmx(client: TestClient, ancienne: str) -> None:
    assert client.get(ancienne).status_code == 404


def test_schema_openapi_type_les_routes_du_front(client: TestClient) -> None:
    schemas = client.get("/openapi.json").json()["components"]["schemas"]
    assert {"Moi", "Connecte", "ListeRapports", "RapportResume", "Statut"} <= set(schemas)
    assert "/app/{path}" not in client.get("/openapi.json").json()["paths"]


def test_connexion_cookie_puis_moi_et_liste(client: TestClient) -> None:
    r = client.post("/api/connexion", json={"login": "relecteur", "mot_de_passe": "relecteur"})
    assert r.status_code == 200
    assert r.json()["role"] == "relecteur"
    # The React app relies on the session cookie only (no token stored in the browser).
    moi = client.get("/api/moi").json()
    assert moi["authentifie"] and moi["nom"] == "Rémi Relecture"
    liste = client.get("/api/rapports").json()
    assert set(liste["compteurs"]) >= {"DISCOVERED", "REVIEW_REQUIRED", "ERROR"}
    assert liste["rapports"] == []
    client.post("/api/deconnexion")
    assert client.get("/api/moi").json()["authentifie"] is False
