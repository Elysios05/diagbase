from __future__ import annotations

import pytest
from sqlalchemy import select

from diagbase import models as m
from diagbase.comptes import (
    CompteError,
    change_password,
    create_user,
    reset_password,
    set_active,
    set_role,
)

BON = "Valbrune2026!"


def _h(client, login, pwd=None):
    r = client.post("/api/connexion", json={"login": login, "mot_de_passe": pwd or login})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['jeton']}"}


def test_service_comptes(session):
    u = create_user(session, " Camille.T ", "Camille T.", m.Role.RELECTEUR, BON, "admin")
    assert u.login == "camille.t" and u.mdp_a_changer
    for login, pwd, msg in (
        ("camille.t", BON, "existe déjà"),
        ("X", BON, "identifiant invalide"),
        ("autre", "court1", "au moins 10"),
        ("autre", "seulementdeslettres", "mêler"),
    ):
        with pytest.raises(CompteError, match=msg):
            create_user(session, login, "Nom", m.Role.LECTEUR, pwd, "admin")
    with pytest.raises(CompteError, match="nom"):
        create_user(session, "autre", " ", m.Role.LECTEUR, BON, "admin")
    with pytest.raises(CompteError, match="actuel incorrect"):
        change_password(session, "camille.t", "faux", "Nouveau-2026")
    with pytest.raises(CompteError, match="différent"):
        change_password(session, "camille.t", BON, BON)
    change_password(session, "camille.t", BON, "Nouveau-2026")
    assert not session.scalar(
        select(m.Utilisateur).where(m.Utilisateur.login == "camille.t")
    ).mdp_a_changer
    reset_password(session, "camille.t", "Provisoire-1", "admin")
    assert session.scalar(
        select(m.Utilisateur).where(m.Utilisateur.login == "camille.t")
    ).mdp_a_changer
    with pytest.raises(CompteError, match="dernier administrateur"):
        set_active(session, "admin", False, "admin")
    with pytest.raises(CompteError, match="dernier administrateur"):
        set_role(session, "admin", m.Role.LECTEUR, "admin")
    with pytest.raises(CompteError, match="inconnu"):
        set_active(session, "personne", False, "admin")
    set_role(session, "camille.t", m.Role.ADMIN, "admin")
    set_active(session, "admin", False, "camille.t")  # another active admin exists now
    journal = [j.detail for j in session.scalars(select(m.Journal))]
    assert any("compte camille.t créé" in d for d in journal)
    assert not any(BON in d or "Provisoire" in d for d in journal)  # never the password


def test_api_comptes(client):
    adm = _h(client, "admin")
    r = client.post(
        "/api/admin/utilisateurs",
        headers=adm,
        json={"login": "nora", "nom": "Nora", "role": "relecteur", "mot_de_passe": BON},
    )
    assert r.status_code == 200
    assert (
        client.post(
            "/api/admin/utilisateurs",
            headers=adm,
            json={"login": "nora", "nom": "Nora", "mot_de_passe": BON},
        ).status_code
        == 400
    )
    nora = _h(client, "nora", BON)
    assert client.get("/api/moi", headers=nora).json()["mdp_a_changer"] is True
    assert client.get("/api/revue", headers=nora).status_code == 200
    assert (
        client.post(
            "/api/moi/mot-de-passe", headers=nora, json={"actuel": "x", "nouveau": "Autre-2026x"}
        ).status_code
        == 400
    )
    assert (
        client.post(
            "/api/moi/mot-de-passe", headers=nora, json={"actuel": BON, "nouveau": "Autre-2026x"}
        ).status_code
        == 200
    )
    client.cookies.clear()
    assert (
        client.post(
            "/api/moi/mot-de-passe", json={"actuel": BON, "nouveau": "Autre-2026x"}
        ).status_code
        == 403
    )
    assert (
        client.put(
            "/api/admin/utilisateurs/nora/actif", headers=adm, json={"actif": False}
        ).status_code
        == 200
    )
    assert (
        client.post(
            "/api/connexion", json={"login": "nora", "mot_de_passe": "Autre-2026x"}
        ).status_code
        == 401
    )
    assert (
        client.put(
            "/api/admin/utilisateurs/nora/mot-de-passe",
            headers=adm,
            json={"mot_de_passe": "Reset-2026xx"},
        ).status_code
        == 200
    )
    assert (
        client.put(
            "/api/admin/utilisateurs/admin/actif", headers=adm, json={"actif": False}
        ).status_code
        == 400
    )
    users = client.get("/api/admin/utilisateurs", headers=adm).json()["utilisateurs"]
    assert {u["login"]: u["actif"] for u in users}["nora"] is False
    assert (
        client.post(
            "/api/admin/utilisateurs",
            headers=_h(client, "relecteur"),
            json={"login": "z", "nom": "z", "mot_de_passe": BON},
        ).status_code
        == 403
    )


def _web_login(client, login, pwd=None):
    client.post("/connexion", data={"login": login, "mot_de_passe": pwd or login})


def test_pages_comptes(client):
    _web_login(client, "admin")
    r = client.post(
        "/admin/utilisateurs/creer",
        data={"login": "ines", "nom": "Inès", "role": "lecteur", "mot_de_passe": BON},
        follow_redirects=True,
    )
    assert "Compte « ines » créé" in r.text
    assert (
        "existe déjà"
        in client.post(
            "/admin/utilisateurs/creer",
            data={"login": "ines", "nom": "Inès", "role": "lecteur", "mot_de_passe": BON},
            follow_redirects=True,
        ).text
    )
    assert (
        "désactivé"
        in client.post(
            "/admin/utilisateurs/ines/actif", data={"actif": "0"}, follow_redirects=True
        ).text
    )
    assert (
        "réactivé"
        in client.post(
            "/admin/utilisateurs/ines/actif", data={"actif": "1"}, follow_redirects=True
        ).text
    )
    assert (
        "réinitialisé"
        in client.post(
            "/admin/utilisateurs/reinitialiser",
            data={"login": "ines", "mot_de_passe": "Reset-2026xx"},
            follow_redirects=True,
        ).text
    )
    assert (
        "rôle relecteur"
        in client.post(
            "/admin/utilisateurs/ines", data={"role": "relecteur"}, follow_redirects=True
        ).text
    )
    client.post("/deconnexion")
    _web_login(client, "ines", "Reset-2026xx")
    page = client.get("/")
    assert "mot de passe est provisoire" in page.text
    assert (
        "confirmation ne correspond"
        in client.post(
            "/compte",
            data={"actuel": "Reset-2026xx", "nouveau": "Mien-2026xx", "confirmation": "autre"},
            follow_redirects=True,
        ).text
    )
    assert (
        "actuel incorrect"
        in client.post(
            "/compte",
            data={"actuel": "faux", "nouveau": "Mien-2026xx", "confirmation": "Mien-2026xx"},
            follow_redirects=True,
        ).text
    )
    r = client.post(
        "/compte",
        data={"actuel": "Reset-2026xx", "nouveau": "Mien-2026xx", "confirmation": "Mien-2026xx"},
        follow_redirects=True,
    )
    assert "Mot de passe changé" in r.text and "provisoire" not in r.text
    assert client.get("/compte").status_code == 200
    client.post("/deconnexion")
    assert client.get("/compte", follow_redirects=True).url.path == "/connexion"
