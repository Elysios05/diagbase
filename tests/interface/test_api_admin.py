"""JSON routes of the React administration screen: duplicates measured before correcting,
merge preview (nothing changed) then merge, standardisation, accounts, maintenance; the
administrator role is checked server-side on every route."""

from __future__ import annotations

from datetime import date

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from diagbase import models as m


def login(client: TestClient, who: str) -> dict[str, str]:
    r = client.post("/api/connexion", json={"login": who, "mot_de_passe": who})
    return {"Authorization": f"Bearer {r.json()['jeton']}"}


def _bien(
    session: Session, adresse: str, ville: str | None = None, surface: float | None = None
) -> m.Bien:
    b = m.Bien(
        adresse=adresse,
        adresse_normalisee=adresse.lower(),
        code_postal="99001",
        ville=ville,
        surface=surface,
        lot="12",
        cle_identite=f"{adresse}|12",
    )
    session.add(b)
    session.flush()
    return b


def _diag(
    session: Session, bien: m.Bien, diagnostiqueur: m.Diagnostiqueur, numero: int, visite: date
) -> m.Diagnostic:
    rapport = m.Rapport(
        fichier_source=f"rapport_{numero}.pdf",
        chemin_stockage=f"var/rapport_{numero}.pdf",
        empreinte_sha256=f"{numero:064d}",
        depose_par="admin",
    )
    session.add(rapport)
    session.flush()
    d = m.Diagnostic(
        rapport_id=rapport.id,
        bien_id=bien.id,
        diagnostiqueur_id=diagnostiqueur.id,
        type_diagnostic="DPE",
        date_visite=visite,
        archetype="classe",
        classe="D",
    )
    session.add(d)
    session.flush()
    return d


@pytest.fixture
def doublon(session: Session) -> tuple[int, int, int]:
    """Two spellings of the same fictitious flat. The removed one has two diagnostics: one
    new to the kept property (moved), one already there (merged, most recent report kept)."""
    diagnostiqueur = m.Diagnostiqueur(
        raison_sociale="Diagnostics Fictifs", numero_certification="X1"
    )
    session.add(diagnostiqueur)
    cible = _bien(session, "12 rue des Tilleuls")
    source = _bien(session, "12 rue des Tilleul", ville="Valbrune", surface=64.0)
    _diag(session, cible, diagnostiqueur, 1, date(2024, 1, 5))
    _diag(session, source, diagnostiqueur, 2, date(2024, 1, 5))  # same diagnostic, newer
    nouveau = _diag(session, source, diagnostiqueur, 3, date(2023, 6, 1))
    session.commit()
    return source.id, cible.id, nouveau.id


ROUTES_ADMIN: list[tuple[str, str, dict[str, object] | None]] = [
    ("GET", "/api/admin/doublons", None),
    ("GET", "/api/admin/biens/fusion-apercu?source_id=1&cible_id=2", None),
    ("POST", "/api/admin/biens/fusionner", {"source_id": 1, "cible_id": 2}),
    ("GET", "/api/admin/fusions", None),
    ("POST", "/api/admin/fusions/1/annuler", None),
    ("GET", "/api/admin/standardisation", None),
    ("POST", "/api/admin/standardiser", {"champ": "bien.ville", "variante": "a", "canonique": "b"}),
    ("GET", "/api/admin/alias", None),
    ("DELETE", "/api/admin/alias/1", None),
    ("GET", "/api/admin/parametres", None),
    ("PUT", "/api/admin/parametres", {"seuil_qualite": 70}),
    ("GET", "/api/admin/utilisateurs", None),
    ("POST", "/api/admin/utilisateurs", {"login": "x", "nom": "X", "mot_de_passe": "a" * 12}),
    ("PUT", "/api/admin/utilisateurs/lecteur/role", {"role": "admin"}),
    ("PUT", "/api/admin/utilisateurs/lecteur/actif", {"actif": False}),
    ("PUT", "/api/admin/utilisateurs/lecteur/mot-de-passe", {"mot_de_passe": "a" * 12}),
    ("POST", "/api/admin/archiver", None),
    ("GET", "/api/admin/sauvegarde", None),
]


@pytest.mark.parametrize(("methode", "url", "corps"), ROUTES_ADMIN)
def test_routes_reservees_a_l_administrateur(
    client: TestClient, methode: str, url: str, corps: dict[str, object] | None
) -> None:
    assert client.request(methode, url, json=corps).status_code in (401, 403)
    for who in ("lecteur", "relecteur"):
        r = client.request(methode, url, json=corps, headers=login(client, who))
        assert r.status_code == 403, (who, url)


def test_doublons_mesure_avant_correction(
    client: TestClient, doublon: tuple[int, int, int]
) -> None:
    source_id, cible_id, _ = doublon
    body = client.get("/api/admin/doublons", headers=login(client, "admin")).json()
    assert (body["nb_biens"], body["nb_groupes"], body["nb_biens_concernes"]) == (2, 1, 2)
    assert [b["id"] for b in body["groupes"][0]] == [cible_id, source_id]
    assert body["groupes"][0][1] == {
        "id": source_id,
        "adresse": "12 rue des Tilleul",
        "code_postal": "99001",
        "ville": "Valbrune",
        "lot": "12",
        "nb_diagnostics": 2,
    }


def test_apercu_avant_apres_sans_rien_changer(
    client: TestClient, session: Session, doublon: tuple[int, int, int]
) -> None:
    source_id, cible_id, nouveau_id = doublon
    adm = login(client, "admin")
    r = client.get(
        "/api/admin/biens/fusion-apercu",
        params={"source_id": source_id, "cible_id": cible_id},
        headers=adm,
    )
    assert r.status_code == 200
    a = r.json()
    assert a["source"]["id"] == source_id and a["cible_avant"]["id"] == cible_id
    assert a["cible_avant"]["ville"] is None and a["cible_avant"]["nb_diagnostics"] == 1
    # Empty fields of the kept property are filled in from the removed one.
    assert a["cible_apres"]["ville"] == "Valbrune" and a["cible_apres"]["surface"] == 64.0
    assert a["cible_apres"]["adresse"] == "12 rue des Tilleuls"
    assert a["champs_completes"] == ["bien.surface", "bien.ville"]
    assert (a["deplaces"], a["fusionnes"], a["cible_apres"]["nb_diagnostics"]) == (1, 1, 2)
    actions = {d["id"]: d for d in a["diagnostics"]}
    assert actions[nouveau_id]["action"] == "deplace"
    fusionne = next(d for d in a["diagnostics"] if d["action"] == "fusionne")
    assert fusionne["rapport_conserve_id"] == fusionne["rapport_id"]  # the newer report wins

    # Nothing changed: both properties and all three diagnostics are still there.
    session.expire_all()
    assert session.get(m.Bien, source_id) is not None
    assert session.scalar(select(func.count()).select_from(m.Diagnostic)) == 3

    # The preview predicts exactly what the merge does.
    res = client.post(
        "/api/admin/biens/fusionner",
        json={"source_id": source_id, "cible_id": cible_id},
        headers=adm,
    ).json()
    fusion_id = res.pop("fusion_id")
    assert res == {"deplaces": 1, "fusionnes": 1, "groupes_avant": 1, "groupes_apres": 0}
    assert session.get(m.Fusion, fusion_id) is not None  # recorded, so it can be undone
    session.expire_all()
    cible = session.get(m.Bien, cible_id)
    assert cible is not None and cible.ville == "Valbrune" and cible.surface == 64.0
    assert len(cible.diagnostics) == 2
    assert session.get(m.Bien, source_id) is None


def test_apercu_refuse_en_francais(client: TestClient, doublon: tuple[int, int, int]) -> None:
    adm = login(client, "admin")
    source_id, _, _ = doublon
    for params, message in (
        ({"source_id": source_id, "cible_id": source_id}, "source et cible identiques"),
        ({"source_id": source_id, "cible_id": 999}, "bien introuvable"),
    ):
        r = client.get("/api/admin/biens/fusion-apercu", params=params, headers=adm)
        assert r.status_code == 400 and r.json()["detail"] == message


def test_standardisation_champs_apercu_puis_application(
    client: TestClient, session: Session, doublon: tuple[int, int, int]
) -> None:
    adm = login(client, "admin")
    champs = client.get("/api/admin/standardisation", headers=adm).json()["champs"]
    assert "bien.ville" in champs and "diagnostiqueur.raison_sociale" in champs
    corps = {"champ": "bien.ville", "variante": "VALBRUNE", "canonique": "Valbrune-sur-Mer"}
    apercu = client.post("/api/admin/standardiser", json=corps, headers=adm).json()
    assert apercu == {"champ": "bien.ville", "lignes_concernees": 1, "applique": False}
    fait = client.post(
        "/api/admin/standardiser", json={**corps, "appliquer": True}, headers=adm
    ).json()
    assert fait["applique"] is True and fait["lignes_concernees"] == 1
    r = client.post("/api/admin/standardiser", json={**corps, "champ": "inconnu"}, headers=adm)
    assert r.status_code == 400 and "non standardisable" in r.json()["detail"]


def test_comptes_liste_typee_avec_les_roles(client: TestClient) -> None:
    adm = login(client, "admin")
    body = client.get("/api/admin/utilisateurs", headers=adm).json()
    assert body["roles"] == ["lecteur", "relecteur", "admin"]
    logins = {u["login"]: u for u in body["utilisateurs"]}
    assert logins["admin"]["role"] == "admin" and logins["admin"]["actif"] is True
    cree = client.post(
        "/api/admin/utilisateurs",
        json={
            "login": " Nouveau ",
            "nom": "Compte fictif",
            "role": "relecteur",
            "mot_de_passe": "provisoire-123",
        },
        headers=adm,
    ).json()
    assert cree == {"login": "nouveau", "role": "relecteur"}
    r = client.put("/api/admin/utilisateurs/nouveau/actif", json={"actif": False}, headers=adm)
    assert r.json() == {"login": "nouveau", "actif": False}
    r = client.put(
        "/api/admin/utilisateurs/nouveau/mot-de-passe",
        json={"mot_de_passe": "autre-provisoire-1"},
        headers=adm,
    )
    assert r.json()["statut"].startswith("réinitialisé")


def test_dernier_administrateur_protege_par_le_serveur(client: TestClient) -> None:
    adm = login(client, "admin")
    r = client.put("/api/admin/utilisateurs/admin/role", json={"role": "lecteur"}, headers=adm)
    assert r.status_code == 400 and r.json()["detail"]


def test_parametres_et_archivage_types(client: TestClient) -> None:
    adm = login(client, "admin")
    p = client.get("/api/admin/parametres", headers=adm).json()
    assert set(p) == {
        "seuil_qualite",
        "fournisseur_ia",
        "modele_ia",
        "max_retry_structure",
        "max_retry_donnees",
        "debit_extractions_minute",
        "alerte_worker_delai_minutes",
        "watchdog_s",
    }
    assert client.put("/api/admin/parametres", json={"seuil_qualite": 72}, headers=adm).json() == {
        "seuil_qualite": 72
    }
    assert client.post("/api/admin/archiver", headers=adm).json() == {"archives": 0}
