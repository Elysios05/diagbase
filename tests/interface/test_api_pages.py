"""Pages of a PDF as images and value zones / field confidence in the API (#105)."""

from __future__ import annotations

import io
from types import SimpleNamespace
from typing import Any

import pytest
from fastapi.testclient import TestClient
from PIL import Image
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas
from sqlalchemy.orm import Session

from diagbase import models as m
from diagbase.api import pages
from diagbase.config import Settings
from diagbase.db import session_factory
from diagbase.extraction import service as extraction_service
from diagbase.pipeline import workers
from tests.factories import FakeExtraction, add_reference, dpe_payload


def login(client: TestClient, who: str) -> dict[str, str]:
    r = client.post("/api/connexion", json={"login": who, "mot_de_passe": who})
    return {"Authorization": f"Bearer {r.json()['jeton']}"}


def pdf_reel(marker: str, nb: int = 2) -> bytes:
    """A real PDF of ``nb`` A4 pages; the trailing marker feeds the fake extraction."""
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    for i in range(nb):
        c.drawString(72, 760, f"Rapport fictif {marker}, page {i + 1}")
        c.showPage()
    c.save()
    return buf.getvalue() + f"\n%marker={marker}\n".encode("latin-1")


def deposer(client: TestClient, headers: dict[str, str], nom: str, contenu: bytes) -> int:
    r = client.post(
        "/api/rapports",
        files={"fichiers": (nom, contenu, "application/octet-stream")},
        headers=headers,
    )
    resultat = r.json()["resultats"][0]
    assert resultat["action"] == "cree", resultat
    rapport_id: int = resultat["rapport_id"]
    return rapport_id


@pytest.fixture
def rapport(client: TestClient) -> int:
    return deposer(client, login(client, "relecteur"), "dpe_p1.pdf", pdf_reel("p1", nb=2))


# --- GET /api/rapports/{id}/pages/{n} -----------------------------------------------------


def test_page_rendue_en_png_a_la_largeur_demandee(client: TestClient, rapport: int) -> None:
    r = client.get(f"/api/rapports/{rapport}/pages/2?largeur=400", headers=login(client, "lecteur"))
    assert r.status_code == 200
    assert r.headers["content-type"] == "image/png"
    image = Image.open(io.BytesIO(r.content))
    assert image.width == 400
    # A4 keeps its proportions (595 x 842 points).
    assert abs(image.height - round(400 * 842 / 595)) <= 1
    assert "max-age" in r.headers["cache-control"]


def test_largeur_plafonnee(client: TestClient, rapport: int) -> None:
    lect = login(client, "lecteur")
    grand = client.get(f"/api/rapports/{rapport}/pages/1?largeur=99999", headers=lect)
    assert Image.open(io.BytesIO(grand.content)).width == pages.LARGEUR_MAX
    petit = client.get(f"/api/rapports/{rapport}/pages/1?largeur=1", headers=lect)
    assert Image.open(io.BytesIO(petit.content)).width == pages.LARGEUR_MIN


def test_cache_http_par_etag(client: TestClient, rapport: int) -> None:
    lect = login(client, "lecteur")
    first = client.get(f"/api/rapports/{rapport}/pages/1", headers=lect)
    etag = first.headers["etag"]
    again = client.get(f"/api/rapports/{rapport}/pages/1", headers={**lect, "If-None-Match": etag})
    assert again.status_code == 304
    assert again.content == b""
    # Another page or width is another image.
    autre = client.get(f"/api/rapports/{rapport}/pages/2", headers={**lect, "If-None-Match": etag})
    assert autre.status_code == 200


def test_page_inexistante(client: TestClient, rapport: int) -> None:
    lect = login(client, "lecteur")
    for n in (0, 3):
        r = client.get(f"/api/rapports/{rapport}/pages/{n}", headers=lect)
        assert r.status_code == 404
        assert r.json()["detail"] == f"Le document n'a pas de page {n}."
    assert client.get("/api/rapports/999/pages/1", headers=lect).status_code == 404


def test_un_word_n_a_pas_de_page(client: TestClient) -> None:
    import docx

    d = docx.Document()
    d.add_paragraph("Rapport Word fictif")
    buf = io.BytesIO()
    d.save(buf)
    rid = deposer(client, login(client, "relecteur"), "constat.docx", buf.getvalue())
    lect = login(client, "lecteur")
    r = client.get(f"/api/rapports/{rid}/pages/1", headers=lect)
    assert r.status_code == 404
    assert "Word" in r.json()["detail"]
    assert client.get(f"/api/rapports/{rid}", headers=lect).json()["nb_pages"] is None


def test_fichier_absent(client: TestClient, session: Session, rapport: int) -> None:
    r = session.get(m.Rapport, rapport)
    assert r is not None
    r.chemin_stockage = "/nulle-part/absent.pdf"
    session.commit()
    lect = login(client, "lecteur")
    assert client.get(f"/api/rapports/{rapport}/pages/1", headers=lect).status_code == 404
    assert client.get(f"/api/rapports/{rapport}", headers=lect).json()["nb_pages"] is None


def test_detail_annonce_les_pages_sans_zone_ni_confiance_avant_extraction(
    client: TestClient, rapport: int
) -> None:
    body = client.get(f"/api/rapports/{rapport}", headers=login(client, "lecteur")).json()
    assert body["nb_pages"] == 2
    assert body["positions"] == {}
    assert body["confiances"] == {}


# --- positions and confidences in the detail and the review --------------------------------

ZONE = {
    "page": 1,
    "x0": 72.0,
    "top": 70.0,
    "x1": 180.0,
    "bottom": 82.0,
    "largeur_page": 595.0,
    "hauteur_page": 842.0,
}


class FauxModuleConfiance:
    """Stands for ``diagbase.quality.confiance`` (#104) with the shape agreed there."""

    @staticmethod
    def confiance_par_champ(session: Session, rapport: m.Rapport) -> dict[str, Any]:
        return {
            "resultat.classe_energie": SimpleNamespace(niveau="sure", raisons=[]),
            "diagnostiqueur.raison_sociale": SimpleNamespace(
                niveau="douteuse", raisons=["Non retrouvé dans le document."]
            ),
        }


@pytest.fixture
def en_revue(
    client: TestClient,
    session: Session,
    settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
) -> int:
    fake = FakeExtraction()
    monkeypatch.setattr(extraction_service, "run_extraction", fake)
    add_reference(session)
    p = dpe_payload(date_visite="2024-02-09")
    p["diagnostiqueur"]["raison_sociale"] = "Diag. Hirondelle"  # disagrees with the reference
    fake.queue("rv", p)
    rid = deposer(client, login(client, "relecteur"), "rv.pdf", pdf_reel("rv"))
    workers.run_until_idle(session_factory(), settings)
    session.expire_all()
    rapport = session.get(m.Rapport, rid)
    assert rapport is not None and rapport.statut == m.Statut.REVIEW_REQUIRED
    monkeypatch.setattr(pages, "_module_confiance", lambda: FauxModuleConfiance)
    monkeypatch.setattr(pages, "_positions_brutes", lambda r: {"resultat.classe_energie": [ZONE]})
    return rid


def test_revue_et_detail_donnent_positions_et_confiances(client: TestClient, en_revue: int) -> None:
    rel = login(client, "relecteur")
    for url in (f"/api/revue/{en_revue}", f"/api/rapports/{en_revue}"):
        body = client.get(url, headers=rel).json()
        assert body["nb_pages"] == 2
        assert body["positions"] == {"resultat.classe_energie": [ZONE]}
        conf = body["confiances"]
        assert conf["resultat.classe_energie"] == {
            "niveau": "sure",
            "raisons": [],
            "libelle": "Classe énergie",
            "valeur": "D",
        }
        assert conf["diagnostiqueur.raison_sociale"]["niveau"] == "douteuse"
        assert conf["diagnostiqueur.raison_sociale"]["valeur"] == "Diag. Hirondelle"


# --- helpers -------------------------------------------------------------------------------


def test_positions_de_lit_la_colonne_quand_elle_existe() -> None:
    assert pages.positions_de(SimpleNamespace()) == {}  # type: ignore[arg-type]
    assert pages.positions_de(SimpleNamespace(positions=None)) == {}  # type: ignore[arg-type]
    zones = pages.positions_de(SimpleNamespace(positions={"bien.adresse": [ZONE]}))  # type: ignore[arg-type]
    assert zones["bien.adresse"][0].page == 1


def test_valeur_chemin() -> None:
    payload = {
        "bien": {"adresse": "1 rue Fictive"},
        "resultat": {
            "points_controle": [
                {"code": "E01", "resultat": "conforme"},
                {"code": "E02", "resultat": "anomalie"},
            ]
        },
    }
    assert pages.valeur_chemin(payload, "bien.adresse") == "1 rue Fictive"
    assert pages.valeur_chemin(payload, "resultat.points_controle[1].resultat") == "anomalie"
    assert pages.valeur_chemin(payload, "resultat.points_controle[E01].resultat") == "conforme"
    assert pages.valeur_chemin(payload, "resultat.points_controle[9].resultat") is None
    assert pages.valeur_chemin(payload, "resultat.points_controle[X].resultat") is None
    assert pages.valeur_chemin(payload, "bien[0].adresse") is None
    assert pages.valeur_chemin(None, "bien.adresse") is None


def test_sans_module_de_confiance_rien_n_est_invente(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(pages, "_module_confiance", lambda: None)
    assert pages.confiances_de(None, SimpleNamespace(json_extrait={"a": 1})) == {}  # type: ignore[arg-type]


def test_nb_pages_d_un_fichier_illisible(tmp_path: Any) -> None:
    faux = tmp_path / "faux.pdf"
    faux.write_bytes(b"pas un pdf")
    assert pages.nb_pages(faux) is None
