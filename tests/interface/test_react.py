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


@pytest.mark.parametrize(
    ("ancienne", "nouvelle"),
    [
        ("/connexion", "/app/connexion"),
        ("/tableau-de-bord", "/app/tableau-de-bord"),
        ("/depot", "/app/depot"),
        ("/suivi", "/app/suivi"),
        ("/suivi?statut=ERROR", "/app/suivi?statut=ERROR"),
        ("/rapports/12", "/app/rapports/12"),
        ("/revue", "/app/revue"),
        ("/revue/suivant", "/app/revue"),
        ("/revue/7", "/app/revue/7"),
        ("/recherche", "/app/questions"),
        ("/admin", "/app/admin"),
        ("/compte", "/app/compte"),
    ],
)
def test_anciennes_adresses_htmx_redirigees(
    client: TestClient, dist: Path, ancienne: str, nouvelle: str
) -> None:
    r = client.get(ancienne, follow_redirects=False)
    assert r.status_code == 302
    assert r.headers["location"] == nouvelle
    assert client.get(ancienne).status_code == 200  # index.html of the build


def test_plus_aucun_fichier_htmx(client: TestClient) -> None:
    assert client.get("/static/htmx.min.js").status_code == 404
