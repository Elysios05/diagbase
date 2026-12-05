"""Every endpoint must declare its role (SPEC §8) — this test fails otherwise."""

from __future__ import annotations

from fastapi.routing import APIRoute

from diagbase.auth import declared_role, iter_api_routes
from diagbase.main import create_app

DOCS = {"/openapi.json", "/docs", "/docs/oauth2-redirect", "/redoc"}


def test_chaque_endpoint_declare_son_role():
    app = create_app()
    missing = []
    checked = 0
    for route in iter_api_routes(app.routes):
        if route.path in DOCS:
            continue
        checked += 1
        if declared_role(route.dependant) is None:
            missing.append(f"{sorted(route.methods)} {route.path}")
    assert checked > 20
    assert not missing, "endpoints sans rôle déclaré : " + ", ".join(missing)


def test_detecte_un_endpoint_sans_role():
    from fastapi import FastAPI

    app = FastAPI()

    @app.get("/oubli")
    def oubli() -> dict[str, str]:
        return {}

    route = next(r for r in app.routes if isinstance(r, APIRoute))
    assert declared_role(route.dependant) is None


def _login(client, login):
    r = client.post("/api/connexion", json={"login": login, "mot_de_passe": login})
    assert r.status_code == 200
    return {"Authorization": f"Bearer {r.json()['jeton']}"}


def test_roles_verifies_cote_serveur(client):
    anon = client.get("/api/moi").json()
    assert anon["role"] == "lecteur" and not anon["authentifie"]
    assert client.get("/api/revue").status_code == 403
    lect = _login(client, "lecteur")
    assert client.get("/api/revue", headers=lect).status_code == 403
    assert client.get("/api/tableau-de-bord", headers=lect).status_code == 200
    rel = _login(client, "relecteur")
    assert client.get("/api/revue", headers=rel).status_code == 200
    assert client.get("/api/admin/journal", headers=rel).status_code == 403
    adm = _login(client, "admin")
    assert client.get("/api/admin/journal", headers=adm).status_code == 200
    assert client.get("/api/revue", headers=adm).status_code == 200  # hierarchy


def test_compte_inconnu_est_lecteur(client):
    from diagbase.config import get_settings
    from diagbase.security import sign_token

    token = sign_token({"sub": "inconnu"}, get_settings().secret_key)
    h = {"Authorization": f"Bearer {token}"}
    me = client.get("/api/moi", headers=h).json()
    assert me == {
        "login": "inconnu",
        "nom": "inconnu",
        "role": "lecteur",
        "authentifie": True,
        "mdp_a_changer": False,
    }
    assert (
        client.post("/api/rapports", headers=h, files={"fichiers": ("a.pdf", b"%PDF-")}).status_code
        == 403
    )


def test_jeton_falsifie_et_mauvais_mot_de_passe(client):
    assert (
        client.post("/api/connexion", json={"login": "admin", "mot_de_passe": "x"}).status_code
        == 401
    )
    h = {"Authorization": "Bearer abc.def"}
    assert client.get("/api/moi", headers=h).json()["login"] == "anonyme"


def test_entete_de_confiance(client, monkeypatch):
    from diagbase.config import get_settings

    h = {"X-Utilisateur": "admin"}
    assert client.get("/api/moi", headers=h).json()["login"] == "anonyme"
    monkeypatch.setattr(get_settings(), "auth_trust_header", True)
    assert client.get("/api/moi", headers=h).json()["role"] == "admin"
