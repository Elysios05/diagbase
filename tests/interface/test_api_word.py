"""Word (.docx) reports in the API (#52): deposited, served with their real type and a correct
name, and flagged as ``docx`` so the screens show the extracted text instead of a PDF viewer."""

from __future__ import annotations

import io

import docx
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from diagbase import models as m
from diagbase.api.documents import nom_telechargement
from tests.factories import pdf_bytes

DOCX_TYPE = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


def login(client: TestClient, who: str) -> dict[str, str]:
    r = client.post("/api/connexion", json={"login": who, "mot_de_passe": who})
    return {"Authorization": f"Bearer {r.json()['jeton']}"}


def docx_bytes(text: str) -> bytes:
    d = docx.Document()
    d.add_paragraph(text)
    buf = io.BytesIO()
    d.save(buf)
    return buf.getvalue()


def deposer(client: TestClient, headers: dict[str, str], nom: str, contenu: bytes) -> int:
    files = {"fichiers": (nom, contenu, "application/octet-stream")}
    r = client.post("/api/rapports", files=files, headers=headers)
    assert r.status_code == 200
    resultat = r.json()["resultats"][0]
    assert resultat["action"] == "cree", resultat
    rapport_id: int = resultat["rapport_id"]
    return rapport_id


def test_un_docx_est_servi_comme_document_word(client: TestClient, session: Session) -> None:
    rel = login(client, "relecteur")
    contenu = docx_bytes("Rapport Word fictif W1")
    rid = deposer(client, rel, "constat_w1.docx", contenu)

    lect = login(client, "lecteur")
    detail = client.get(f"/api/rapports/{rid}", headers=lect).json()
    assert detail["format"] == "docx"
    assert (
        next(
            r
            for r in client.get("/api/rapports", headers=lect).json()["rapports"]
            if r["id"] == rid
        )["format"]
        == "docx"
    )

    for route in ("document", "pdf"):  # the older address keeps working, with the real type
        r = client.get(f"/api/rapports/{rid}/{route}", headers=lect)
        assert r.status_code == 200, route
        assert r.headers["content-type"] == DOCX_TYPE
        disposition = r.headers["content-disposition"]
        assert disposition.startswith("attachment") and 'filename="constat_w1.docx"' in disposition
        assert r.content == contenu

    # The review screen gets the format too (its preview is the extracted text).
    rapport = session.get(m.Rapport, rid)
    assert rapport is not None
    rapport.statut = m.Statut.REVIEW_REQUIRED
    rapport.texte_pdf = "Rapport Word fictif W1"
    session.commit()
    ecran = client.get(f"/api/revue/{rid}", headers=rel).json()
    assert ecran["format"] == "docx"
    texte = client.get(f"/api/rapports/{rid}/texte", headers=lect).json()
    assert texte["texte"] == "Rapport Word fictif W1"


def test_un_pdf_reste_affiche_dans_le_navigateur(client: TestClient) -> None:
    rid = deposer(client, login(client, "relecteur"), "dpe_p1.pdf", pdf_bytes("p1"))
    lect = login(client, "lecteur")
    assert client.get(f"/api/rapports/{rid}", headers=lect).json()["format"] == "pdf"
    r = client.get(f"/api/rapports/{rid}/document", headers=lect)
    assert r.status_code == 200
    assert r.headers["content-type"] == "application/pdf"
    assert r.headers["content-disposition"].startswith("inline")
    assert 'filename="dpe_p1.pdf"' in r.headers["content-disposition"]


def test_nom_propose_avec_la_bonne_extension() -> None:
    def rapport(fichier: str, chemin: str) -> m.Rapport:
        return m.Rapport(id=3, fichier_source=fichier, chemin_stockage=chemin)

    assert nom_telechargement(rapport("rapport.docx", "/s/ab/ab.docx")) == "rapport.docx"
    assert nom_telechargement(rapport("RAPPORT.DOCX", "/s/ab/ab.docx")) == "RAPPORT.DOCX"
    assert nom_telechargement(rapport("rapport", "/s/ab/ab.docx")) == "rapport.docx"
    assert nom_telechargement(rapport("scan.pdf", "/s/ab/ab.pdf")) == "scan.pdf"
    assert nom_telechargement(rapport("", "/s/ab/ab.pdf")) == "rapport_3.pdf"
