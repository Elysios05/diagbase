"""Issue #94: "Mon compte" in React calls ``POST /api/moi/mot-de-passe``.

Every role may change its own password; the server checks the current password and the
password rules, and its French refusal is what the screen shows word for word."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from diagbase import models as m

NOUVEAU = "Nouveau-2026x"


def login(client: TestClient, who: str, mot_de_passe: str | None = None) -> dict[str, str]:
    r = client.post("/api/connexion", json={"login": who, "mot_de_passe": mot_de_passe or who})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['jeton']}"}


@pytest.mark.parametrize("role", ["lecteur", "relecteur", "admin"])
def test_chaque_role_change_son_mot_de_passe(client: TestClient, role: str) -> None:
    r = client.post(
        "/api/moi/mot-de-passe",
        headers=login(client, role),
        json={"actuel": role, "nouveau": NOUVEAU},
    )
    assert r.status_code == 200
    assert r.json() == {"statut": "mot de passe changé"}
    client.cookies.clear()
    # The new password opens the session, the old one no longer does.
    login(client, role, NOUVEAU)
    ancien = client.post("/api/connexion", json={"login": role, "mot_de_passe": role})
    assert ancien.status_code == 401


@pytest.mark.parametrize(
    ("actuel", "nouveau", "message"),
    [
        ("faux", NOUVEAU, "mot de passe actuel incorrect"),
        ("lecteur", "court-1", "le mot de passe doit faire au moins 10 caractères"),
        ("lecteur", "seulementdeslettres", "le mot de passe doit mêler lettres et chiffres"),
    ],
)
def test_refus_en_francais(client: TestClient, actuel: str, nouveau: str, message: str) -> None:
    r = client.post(
        "/api/moi/mot-de-passe",
        headers=login(client, "lecteur"),
        json={"actuel": actuel, "nouveau": nouveau},
    )
    assert r.status_code == 400
    assert r.json()["detail"].startswith(message)


def test_visiteur_anonyme_refuse(client: TestClient) -> None:
    r = client.post("/api/moi/mot-de-passe", json={"actuel": "x", "nouveau": NOUVEAU})
    assert r.status_code == 403
    assert "Connectez-vous" in r.json()["detail"]


def test_changement_journalise_et_provisoire_leve(client: TestClient, session: Session) -> None:
    adm = login(client, "admin")
    r = client.put(
        "/api/admin/utilisateurs/lecteur/mot-de-passe",
        headers=adm,
        json={"mot_de_passe": "Provisoire-1"},
    )
    assert r.status_code == 200, r.text
    client.cookies.clear()
    lec = login(client, "lecteur", "Provisoire-1")
    assert client.get("/api/moi", headers=lec).json()["mdp_a_changer"] is True

    r = client.post(
        "/api/moi/mot-de-passe", headers=lec, json={"actuel": "Provisoire-1", "nouveau": NOUVEAU}
    )
    assert r.status_code == 200
    assert client.get("/api/moi", headers=lec).json()["mdp_a_changer"] is False
    details = session.scalars(select(m.Journal.detail)).all()
    assert any("mot de passe changé" in str(d) for d in details)
    assert not any(NOUVEAU in str(d) for d in details)  # never the password itself
