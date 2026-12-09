"""JSON routes of the React dashboard (issues #23 and #56): typed dashboard with drift alerts,
pipeline progress, extraction cap (administrator only, journaled), self-test and journal."""

from __future__ import annotations

from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from diagbase import models as m
from diagbase.models import utcnow
from diagbase.pipeline.arriere import debit_max


def login(client: TestClient, who: str) -> dict[str, str]:
    r = client.post("/api/connexion", json={"login": who, "mot_de_passe": who})
    return {"Authorization": f"Bearer {r.json()['jeton']}"}


def _rapport(session: Session, n: int, statut: m.Statut = m.Statut.DISCOVERED) -> m.Rapport:
    r = m.Rapport(
        fichier_source=f"rapport_{n}.pdf",
        chemin_stockage=f"var/rapport_{n}.pdf",
        empreinte_sha256=f"{n:064d}",
        depose_par="demo",
        statut=statut.value,
        json_extrait={"diagnostiqueur": {"raison_sociale": "Cabinet Fictif Alpha"}},
    )
    session.add(r)
    session.flush()
    return r


@pytest.fixture
def chute_dpe(session: Session) -> None:
    """40 first scores of DPE reports: 20 around 85, then 20 around 60 (a 25-point drop)."""
    debut = utcnow() - timedelta(days=3)
    for i in range(40):
        r = _rapport(session, i + 1, m.Statut.COMMITTED)
        session.add(
            m.ScoreHistorique(
                rapport_id=r.id,
                calcule_le=debut + timedelta(minutes=i),
                score=85 if i < 20 else 60,
                type_diagnostic="DPE",
                version_moteur="test",
            )
        )
    session.commit()


def test_tableau_de_bord_type_sans_derive(client: TestClient) -> None:
    body = client.get("/api/tableau-de-bord", headers=login(client, "lecteur")).json()
    for cle in (
        "volumes",
        "taux_validation_auto",
        "file_de_revue",
        "cout_ia_total",
        "worker_dernier_battement_s",
    ):
        assert cle in body
    # The older global indicator only served the HTMX page, removed in #26.
    assert "derive" not in body
    assert body["alertes_derive"] == []
    assert body["seuil_derive_points"] == 10.0


def test_tableau_de_bord_alertes_de_derive_expliquees(client: TestClient, chute_dpe: None) -> None:
    body = client.get("/api/tableau-de-bord", headers=login(client, "lecteur")).json()
    alertes = {(a["dimension"], a["valeur"]): a for a in body["alertes_derive"]}
    assert set(alertes) == {("type", "DPE"), ("cabinet", "Cabinet Fictif Alpha")}
    dpe = alertes[("type", "DPE")]
    assert (dpe["moyenne_precedente"], dpe["moyenne_recente"], dpe["baisse_points"]) == (
        85.0,
        60.0,
        25.0,
    )
    assert "25,0 points" in dpe["message"]


def test_progression_et_plafond(client: TestClient, session: Session) -> None:
    for i in range(3):
        _rapport(session, 100 + i)
    _rapport(session, 200, m.Statut.REVIEW_REQUIRED)
    session.commit()
    lect = login(client, "lecteur")
    p = client.get("/api/pipeline/progression", headers=lect).json()
    assert (p["total"], p["en_file"], p["en_attente_humaine"], p["termines"]) == (4, 3, 1, 0)
    assert p["pourcentage"] == 25.0
    assert p["debit_max"] is None and p["fenetre_minutes"] == 5

    adm = login(client, "admin")
    r = client.put("/api/admin/debit", json={"debit_extractions_minute": 30}, headers=adm)
    assert r.json() == {"debit_extractions_minute": 30}
    assert client.get("/api/pipeline/progression", headers=lect).json()["debit_max"] == 30
    assert client.get("/api/admin/parametres", headers=adm).json()["debit_extractions_minute"] == 30


def test_plafond_journalise_et_lu_par_la_pipeline(client: TestClient, session: Session) -> None:
    adm = login(client, "admin")
    client.put("/api/admin/debit", json={"debit_extractions_minute": 30}, headers=adm)
    session.expire_all()
    assert debit_max(session) == 30
    r = client.put("/api/admin/debit", json={"debit_extractions_minute": 0}, headers=adm)
    assert r.json() == {"debit_extractions_minute": None}
    session.expire_all()
    assert debit_max(session) is None
    details = session.scalars(
        select(m.Journal.detail)
        .where(m.Journal.evenement == "configuration")
        .order_by(m.Journal.id)
    ).all()
    assert details == [
        "débit d'extractions : sans plafond → 30 par minute",
        "débit d'extractions : 30 par minute → sans plafond",
    ]
    assert all(
        j.acteur == "admin"
        for j in session.scalars(select(m.Journal).where(m.Journal.evenement == "configuration"))
    )


@pytest.mark.parametrize("valeur", [-1, 10_001])
def test_plafond_hors_bornes_refuse_en_francais(client: TestClient, valeur: int) -> None:
    r = client.put(
        "/api/admin/debit",
        json={"debit_extractions_minute": valeur},
        headers=login(client, "admin"),
    )
    assert r.status_code == 400
    assert r.json()["detail"].startswith("Le débit doit être compris entre 0")


@pytest.mark.parametrize(
    ("methode", "url", "corps"),
    [
        ("PUT", "/api/admin/debit", {"debit_extractions_minute": 5}),
        ("PUT", "/api/admin/alerte-worker", {"alerte_worker_delai_minutes": 10}),
        ("GET", "/api/admin/autotest", None),
        ("GET", "/api/admin/journal", None),
    ],
)
def test_routes_reservees_a_l_administrateur(
    client: TestClient, methode: str, url: str, corps: dict[str, object] | None
) -> None:
    assert client.request(methode, url, json=corps).status_code in (401, 403)
    for who in ("lecteur", "relecteur"):
        r = client.request(methode, url, json=corps, headers=login(client, who))
        assert r.status_code == 403, (who, url)


def test_autotest_et_journal_types(client: TestClient, session: Session) -> None:
    rapport = _rapport(session, 300)
    session.add(m.Journal(rapport_id=rapport.id, acteur="systeme", etat_apres="DISCOVERED"))
    session.commit()
    adm = login(client, "admin")
    auto = client.get("/api/admin/autotest", headers=adm).json()
    assert set(auto) == {"ok", "controles"}
    assert all(set(c) == {"controle", "ok", "detail"} for c in auto["controles"])
    entrees = client.get("/api/admin/journal?limite=5", headers=adm).json()["entrees"]
    assert entrees[0]["rapport_id"] == rapport.id
    assert entrees[0]["transition"] == "∅ → DISCOVERED"
