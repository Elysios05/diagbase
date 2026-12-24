"""Issue #135, point 1: a provisional password is enforced server-side.

Until the password is changed, every non-public route is refused (403, French message), except
"who am I" and "change my password"; logout is public. One test per route: a route added later is
covered automatically."""

from __future__ import annotations

import re

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import update
from sqlalchemy.orm import Session

from diagbase import models as m
from diagbase.auth import MDP_PROVISOIRE, allows_provisional, declared_role, iter_api_routes
from diagbase.main import create_app

DOCS = {"/openapi.json", "/docs", "/docs/oauth2-redirect", "/redoc"}
AUTORISEES = {("GET", "/api/moi"), ("POST", "/api/moi/mot-de-passe")}


def _routes() -> list[tuple[str, str, bool]]:
    out = []
    for route in iter_api_routes(create_app().routes):
        if route.path in DOCS:
            continue
        public = declared_role(route.dependant) == "public"
        for method in sorted(route.methods):
            out.append((method, route.path, public or allows_provisional(route.dependant)))
    return out


ROUTES = _routes()
BLOQUEES = [(meth, path) for meth, path, ok in ROUTES if not ok]


def _concrete(path: str) -> str:
    return re.sub(r"\{[^}]+\}", "1", path)


@pytest.fixture
def provisoire(client: TestClient, session: Session) -> dict[str, str]:
    """The demo admin (every role) with a provisional password."""
    session.execute(
        update(m.Utilisateur).where(m.Utilisateur.login == "admin").values(mdp_a_changer=True)
    )
    session.commit()
    r = client.post("/api/connexion", json={"login": "admin", "mot_de_passe": "admin"})
    assert r.status_code == 200, r.text
    client.cookies.clear()
    return {"Authorization": f"Bearer {r.json()['jeton']}"}


def test_seules_les_routes_prevues_restent_ouvertes() -> None:
    ouvertes = {(meth, path) for meth, path, ok in ROUTES if ok and path.startswith("/api/")}
    publiques = {
        ("GET", "/api/health"),
        ("POST", "/api/connexion"),
        ("POST", "/api/deconnexion"),
        ("GET", "/api/aide/guide-utilisateur"),
        ("GET", "/api/aide/images/{chemin:path}"),
    }
    assert ouvertes == AUTORISEES | publiques
    assert len(BLOQUEES) > 40


@pytest.mark.parametrize(("method", "path"), BLOQUEES, ids=[f"{m} {p}" for m, p in BLOQUEES])
def test_route_refusee_tant_que_le_mot_de_passe_est_provisoire(
    client: TestClient, provisoire: dict[str, str], method: str, path: str
) -> None:
    r = client.request(method, _concrete(path), headers=provisoire)
    assert r.status_code == 403, r.text
    assert r.json()["detail"] == MDP_PROVISOIRE


def test_qui_suis_je_et_deconnexion_restent_possibles(
    client: TestClient, provisoire: dict[str, str]
) -> None:
    moi = client.get("/api/moi", headers=provisoire)
    assert moi.status_code == 200 and moi.json()["mdp_a_changer"] is True
    assert client.post("/api/deconnexion", headers=provisoire).status_code == 200


def test_changer_le_mot_de_passe_debloque(client: TestClient, provisoire: dict[str, str]) -> None:
    assert client.get("/api/tableau-de-bord", headers=provisoire).status_code == 403
    r = client.post(
        "/api/moi/mot-de-passe",
        headers=provisoire,
        json={"actuel": "admin", "nouveau": "Nouveau-2026x"},
    )
    assert r.status_code == 200, r.text
    # Its answer holds the cookie of a new session (the former one ends with the password).
    assert client.get("/api/tableau-de-bord").status_code == 200
    assert client.get("/api/admin/journal").status_code == 200


def test_compte_normal_non_bloque(client: TestClient) -> None:
    r = client.post("/api/connexion", json={"login": "lecteur", "mot_de_passe": "lecteur"})
    h = {"Authorization": f"Bearer {r.json()['jeton']}"}
    assert client.get("/api/tableau-de-bord", headers=h).status_code == 200
