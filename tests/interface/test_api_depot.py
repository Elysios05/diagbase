"""JSON routes of the React deposit screen: typed result per file, limits shown before
sending, role checked server-side."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from diagbase import models as m
from diagbase.api import rapports as api_rapports
from tests.factories import pdf_bytes


def login(client: TestClient, who: str) -> dict[str, str]:
    r = client.post("/api/connexion", json={"login": who, "mot_de_passe": who})
    return {"Authorization": f"Bearer {r.json()['jeton']}"}


def envoyer(
    client: TestClient, headers: dict[str, str], *fichiers: tuple[str, bytes]
) -> list[dict[str, object]]:
    files = [("fichiers", (nom, contenu, "application/pdf")) for nom, contenu in fichiers]
    r = client.post("/api/rapports", files=files, headers=headers)
    assert r.status_code == 200
    resultats: list[dict[str, object]] = r.json()["resultats"]
    return resultats


def test_depot_et_limites_refuses_au_lecteur(client: TestClient) -> None:
    files = {"fichiers": ("a.pdf", pdf_bytes("a"), "application/pdf")}
    assert client.post("/api/rapports", files=files).status_code == 403
    lect = login(client, "lecteur")
    assert client.post("/api/rapports", files=files, headers=lect).status_code == 403
    assert client.get("/api/rapports/limites-depot", headers=lect).status_code == 403
    for who in ("relecteur", "admin"):
        r = client.get("/api/rapports/limites-depot", headers=login(client, who))
        assert r.status_code == 200, who


def test_limites_annoncees(client: TestClient) -> None:
    body = client.get("/api/rapports/limites-depot", headers=login(client, "relecteur")).json()
    assert body["formats"] == ["PDF", "Word (.docx)"]
    assert body["accept"] == (
        "application/pdf,.pdf,"
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document,.docx,"
        "application/zip,.zip"
    )
    assert body["taille_max_mo"] == 50
    assert body["taille_max_archive_mo"] == 200 and body["max_documents"] == 200
    assert body["dossier_surveille"]


def test_un_resultat_par_fichier(client: TestClient, session: Session) -> None:
    rel = login(client, "relecteur")
    res = envoyer(client, rel, ("a.pdf", pdf_bytes("a")), ("notes.txt", b"pas un pdf"))
    assert [r["action"] for r in res] == ["cree", "refuse"]
    assert res[0]["fichier"] == "a.pdf" and isinstance(res[0]["rapport_id"], int)
    assert res[1] == {
        "fichier": "notes.txt",
        "action": "refuse",
        "rapport_id": None,
        "message": (
            "« notes.txt » n'est ni un PDF ni un document Word (.docx) : "
            "formats acceptés : PDF, .docx"
        ),
        "nb_rapports": 0,
        "rapport_ids": [],
        "rapports": [],
        "liasse_id": None,
    }
    rapport = session.get(m.Rapport, res[0]["rapport_id"])
    assert rapport is not None and rapport.depose_par == "relecteur"
    # A single file: one report, no bundle.
    assert res[0]["nb_rapports"] == 1 and res[0]["rapport_ids"] == [res[0]["rapport_id"]]
    assert res[0]["liasse_id"] is None
    assert res[0]["rapports"] == [
        {"id": res[0]["rapport_id"], "type": None, "page_debut": None, "page_fin": None}
    ]


def test_en_cours_refuse_puis_doublon_puis_remplace(client: TestClient, session: Session) -> None:
    rel = login(client, "relecteur")
    (premier,) = envoyer(client, rel, ("b.pdf", pdf_bytes("b")))
    rid = premier["rapport_id"]

    # Still waiting for the workers: refused, with the reason.
    (encore,) = envoyer(client, rel, ("b.pdf", pdf_bytes("b")))
    assert encore["action"] == "refuse"
    assert "en cours de traitement" in str(encore["message"])
    assert "état « Déposé »" in str(encore["message"])  # the label, not the code (issue #135)

    # Already filed: ignored, linked to the known report.
    rapport = session.get(m.Rapport, rid)
    assert rapport is not None
    rapport.statut = m.Statut.COMMITTED.value
    session.commit()
    (doublon,) = envoyer(client, rel, ("copie.pdf", pdf_bytes("b")))
    assert doublon["action"] == "doublon" and doublon["rapport_id"] == rid

    # Rejected: a new version of the same file replaces it.
    rapport.statut = m.Statut.REJECTED.value
    session.commit()
    (remplace,) = envoyer(client, rel, ("b.pdf", pdf_bytes("b-v2")))
    assert remplace["action"] == "remplace" and remplace["rapport_id"] == rid


def test_fichier_trop_gros_refuse_sans_etre_lu(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(api_rapports, "MAX_SIZE", 10)
    rel = login(client, "relecteur")
    (res,) = envoyer(client, rel, ("gros.pdf", pdf_bytes("un contenu de plus de dix octets")))
    assert res == {
        "fichier": "gros.pdf",
        "action": "refuse",
        "rapport_id": None,
        "message": "« gros.pdf » dépasse 0 Mo",
        "nb_rapports": 0,
        "rapport_ids": [],
        "rapports": [],
        "liasse_id": None,
    }
    limites = client.get("/api/rapports/limites-depot", headers=rel).json()
    assert limites["taille_max_mo"] == 0
