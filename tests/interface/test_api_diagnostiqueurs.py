"""Duplicate diagnosticians screen API (issue #89) and the reviewer counter (issue #25)."""

from __future__ import annotations

from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from diagbase import models as m
from diagbase.models import Statut, utcnow

from .test_api_admin import _bien, _diag, login


@pytest.fixture
def jumeaux(session: Session) -> tuple[int, int]:
    """Two spellings of the same fictitious company; the twin has one diagnostic."""
    a = m.Diagnostiqueur(
        raison_sociale="Cabinet Fictif",
        numero_certification="F-1",
        organisme_certificateur="Organisme Test",
    )
    b = m.Diagnostiqueur(raison_sociale="CABINET FICTIF", numero_certification="F-1-B")
    session.add_all([a, b])
    session.flush()
    _diag(session, _bien(session, "1 rue Test"), a, 1, date(2024, 1, 5))
    _diag(session, _bien(session, "2 rue Test"), a, 2, date(2024, 2, 5))
    _diag(session, _bien(session, "3 rue Test"), b, 3, date(2024, 3, 5))
    b.organisme_certificateur = "ORGANISME TEST"
    session.commit()
    return a.id, b.id


ROUTES = [
    ("GET", "/api/admin/diagnostiqueurs/doublons", None),
    ("GET", "/api/admin/diagnostiqueurs/fusion-apercu?source_id=1&cible_id=2", None),
    (
        "POST",
        "/api/admin/diagnostiqueurs/fusionner",
        {"source_id": 1, "cible_id": 2, "confirme": True},
    ),
]


@pytest.mark.parametrize(("methode", "url", "corps"), ROUTES)
def test_reserve_a_l_administrateur(
    client: TestClient, methode: str, url: str, corps: dict[str, object] | None
) -> None:
    assert client.request(methode, url, json=corps).status_code in (401, 403)
    for who in ("lecteur", "relecteur"):
        r = client.request(methode, url, json=corps, headers=login(client, who))
        assert r.status_code == 403, (who, url)


def test_detection_et_apercu(client: TestClient, jumeaux: tuple[int, int]) -> None:
    a, b = jumeaux
    adm = login(client, "admin")
    body = client.get("/api/admin/diagnostiqueurs/doublons", headers=adm).json()
    assert body["nb_groupes"] == 1
    groupe = body["groupes"][0]
    assert [x["id"] for x in groupe["membres"]] == [a, b]
    assert groupe["cible_suggeree_id"] == a

    r = client.get(
        "/api/admin/diagnostiqueurs/fusion-apercu",
        params={"source_id": b, "cible_id": a},
        headers=adm,
    )
    assert r.status_code == 200, r.text
    apercu = r.json()
    assert apercu["doublon_probable"] is True
    assert apercu["diagnostics_deplaces"] == 1
    assert apercu["diagnostics_fusionnes"] == 0
    assert any("F-1-B" in w for w in apercu["avertissements"])


def test_apercu_ne_change_rien_et_refuse_en_francais(
    client: TestClient, session: Session, jumeaux: tuple[int, int]
) -> None:
    a, b = jumeaux
    adm = login(client, "admin")
    client.get(
        "/api/admin/diagnostiqueurs/fusion-apercu",
        params={"source_id": b, "cible_id": a},
        headers=adm,
    )
    assert session.get(m.Diagnostiqueur, b) is not None
    r = client.get(
        "/api/admin/diagnostiqueurs/fusion-apercu",
        params={"source_id": a, "cible_id": a},
        headers=adm,
    )
    assert r.status_code == 400 and r.json()["detail"]


def test_fusion_refusee_sans_confirmation(
    client: TestClient, session: Session, jumeaux: tuple[int, int]
) -> None:
    a, b = jumeaux
    adm = login(client, "admin")
    r = client.post(
        "/api/admin/diagnostiqueurs/fusionner",
        json={"source_id": b, "cible_id": a},
        headers=adm,
    )
    assert r.status_code == 400
    assert "confirmation" in r.json()["detail"]
    assert session.get(m.Diagnostiqueur, b) is not None


def test_fusion_puis_annulation_depuis_l_historique(
    client: TestClient, session: Session, jumeaux: tuple[int, int]
) -> None:
    a, b = jumeaux
    adm = login(client, "admin")
    r = client.post(
        "/api/admin/diagnostiqueurs/fusionner",
        json={"source_id": b, "cible_id": a, "confirme": True},
        headers=adm,
    )
    assert r.status_code == 200, r.text
    assert (r.json()["deplaces"], r.json()["fusionnes"]) == (1, 0)
    fusion_id = r.json()["fusion_id"]
    session.expire_all()
    assert session.get(m.Diagnostiqueur, b) is None
    assert client.get("/api/admin/diagnostiqueurs/doublons", headers=adm).json()["nb_groupes"] == 0

    h = client.get("/api/admin/fusions", headers=adm).json()["fusions"][0]
    assert (h["id"], h["entite"], h["source_adresse"]) == (
        fusion_id,
        "diagnostiqueur",
        "CABINET FICTIF",
    )

    r = client.post(f"/api/admin/fusions/{fusion_id}/annuler", headers=adm)
    assert r.status_code == 200, r.text
    session.expire_all()
    assert session.get(m.Diagnostiqueur, b) is not None
    assert client.get("/api/admin/diagnostiqueurs/doublons", headers=adm).json()["nb_groupes"] == 1
    # A second undo is refused with the reason.
    r = client.post(f"/api/admin/fusions/{fusion_id}/annuler", headers=adm)
    assert r.status_code == 409 and r.json()["detail"]


# --- Reviewer counter (issue #25) -------------------------------------------------------


def _en_revue(session: Session, n: int, verrou_par: str | None = None) -> None:
    for i in range(n):
        session.add(
            m.Rapport(
                fichier_source=f"r{verrou_par}{i}.pdf",
                chemin_stockage=f"var/r{verrou_par}{i}.pdf",
                empreinte_sha256=f"{verrou_par or 'x'}{i}".ljust(64, "0"),
                depose_par="admin",
                statut=Statut.REVIEW_REQUIRED.value,
                verrou_par=verrou_par,
                verrou_jusqua=utcnow() + timedelta(minutes=10) if verrou_par else None,
            )
        )
    session.commit()


def test_compteur_reserve_au_relecteur(client: TestClient) -> None:
    assert client.get("/api/relecteur/attente").status_code in (401, 403)
    r = client.get("/api/relecteur/attente", headers=login(client, "lecteur"))
    assert r.status_code == 403
    assert client.get("/api/relecteur/attente", headers=login(client, "admin")).status_code == 200


def test_compteur_en_revue_dont_verrouilles(client: TestClient, session: Session) -> None:
    rel = login(client, "relecteur")
    assert client.get("/api/relecteur/attente", headers=rel).json() == {
        "en_revue": 0,
        "disponibles": 0,
        "verrouilles": 0,
    }
    _en_revue(session, 3)
    _en_revue(session, 1, verrou_par="admin")  # opened by a colleague
    _en_revue(session, 1, verrou_par="relecteur")  # my own lock still counts as mine
    # A report in another state is not counted.
    session.add(
        m.Rapport(
            fichier_source="ok.pdf",
            chemin_stockage="var/ok.pdf",
            empreinte_sha256="o" * 64,
            depose_par="admin",
            statut=Statut.COMMITTED.value,
        )
    )
    session.commit()
    assert client.get("/api/relecteur/attente", headers=rel).json() == {
        "en_revue": 5,
        "disponibles": 4,
        "verrouilles": 1,
    }
