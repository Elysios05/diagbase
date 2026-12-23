"""JSON routes of the React detail and review screens: explained score, typed detail,
review queue in priority order."""

from __future__ import annotations

from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from diagbase import models as m
from diagbase.config import Settings
from diagbase.db import session_factory
from diagbase.extraction import service as extraction_service
from diagbase.pipeline import workers
from tests.factories import FakeExtraction, add_reference, dpe_payload, pdf_bytes


@pytest.fixture
def fake(monkeypatch: pytest.MonkeyPatch) -> FakeExtraction:
    f = FakeExtraction()
    monkeypatch.setattr(extraction_service, "run_extraction", f)
    return f


def login(client: TestClient, who: str) -> dict[str, str]:
    r = client.post("/api/connexion", json={"login": who, "mot_de_passe": who})
    return {"Authorization": f"Bearer {r.json()['jeton']}"}


def deposer(
    client: TestClient, fake: FakeExtraction, headers: dict[str, str], lots: dict[str, Any]
) -> None:
    """Deposit one PDF per marker; the fake extraction returns the given payload."""
    for marker, payload in lots.items():
        fake.queue(marker, payload)
        client.post(
            "/api/rapports",
            files={"fichiers": (f"{marker}.pdf", pdf_bytes(marker), "application/pdf")},
            headers=headers,
        )


def diagnostiqueur(nom: str, jour: int) -> dict[str, Any]:
    p = dpe_payload(date_visite=f"2024-02-{jour:02d}")
    p["diagnostiqueur"]["raison_sociale"] = nom
    return p


@pytest.fixture
def en_revue(
    client: TestClient, session: Session, settings: Settings, fake: FakeExtraction
) -> dict[str, int]:
    """Three reports under review: one alone with its cause (deposited first), then two
    sharing the same cause (one decision would repair both)."""
    add_reference(session)
    rel = login(client, "relecteur")
    deposer(
        client,
        fake,
        rel,
        {
            "seul": diagnostiqueur("Hirondelle Diagnostic", 9),
            "g1": diagnostiqueur("Diag. Hirondelle", 10),
            "g2": diagnostiqueur("Diag. Hirondelle", 11),
        },
    )
    workers.run_until_idle(session_factory(), settings)
    ids = {r.fichier_source.removesuffix(".pdf"): r.id for r in session.query(m.Rapport).all()}
    assert all(
        session.get(m.Rapport, i).statut == m.Statut.REVIEW_REQUIRED  # type: ignore[union-attr]
        for i in ids.values()
    )
    return ids


# --- GET /api/rapports/{id}/score ---------------------------------------------------------


def test_score_explique_lisible_par_un_lecteur(
    client: TestClient, en_revue: dict[str, int]
) -> None:
    r = client.get(f"/api/rapports/{en_revue['g1']}/score", headers=login(client, "lecteur"))
    assert r.status_code == 200
    body = r.json()
    assert body["rapport_id"] == en_revue["g1"]
    # The explanation adds up to the stored score: no hidden point.
    assert body["somme"] == body["score"]
    assert body["synthese"].startswith(f"Score {body['score']}/100")
    perdus = [c for c in body["criteres"] if c["points_perdus"] > 0]
    assert perdus and all(c["raison"] for c in perdus)
    assert "diagnostiqueur.raison_sociale" in body["champs_en_cause"]
    # Each technical path comes with its readable label, in the same order.
    assert "raison sociale du diagnostiqueur" in body["champs_en_cause_libelles"]
    for c in body["criteres"]:
        assert len(c["champs_en_cause_libelles"]) == len(c["champs_en_cause"])


def test_score_409_sans_evaluation(
    client: TestClient, session: Session, fake: FakeExtraction
) -> None:
    rel = login(client, "relecteur")
    deposer(client, fake, rel, {"neuf": dpe_payload()})  # deposited, never processed
    rid = session.query(m.Rapport).one().id
    r = client.get(f"/api/rapports/{rid}/score", headers=rel)
    assert r.status_code == 409
    assert "pas encore de score" in r.json()["detail"]


def test_score_409_si_evaluation_incoherente(
    client: TestClient, session: Session, en_revue: dict[str, int]
) -> None:
    rapport = session.get(m.Rapport, en_revue["seul"])
    assert rapport is not None and rapport.score_qualite is not None
    # stored score no longer matches the stored evaluation (and stays within 0–100)
    rapport.score_qualite += 7 if rapport.score_qualite <= 93 else -7
    session.commit()
    r = client.get(f"/api/rapports/{rapport.id}/score", headers=login(client, "lecteur"))
    assert r.status_code == 409
    assert "ne peut pas être expliqué" in r.json()["detail"]


def test_score_404(client: TestClient) -> None:
    lect = login(client, "lecteur")
    assert client.get("/api/rapports/999/score", headers=lect).status_code == 404


# --- GET /api/rapports/{id} ---------------------------------------------------------------


def test_detail_donne_le_bien_l_extrait_et_le_journal(
    client: TestClient, en_revue: dict[str, int]
) -> None:
    body = client.get(f"/api/rapports/{en_revue['g1']}", headers=login(client, "lecteur")).json()
    assert body["bien"]["ville"] == "Valbrune" and body["bien"]["surface"] == 64.0
    assert body["extrait_justificatif"] == "Classe énergie : D (230 kWh/m²/an)"
    assert body["diagnostics"] == []  # nothing committed while under review
    assert body["journal"][-1]["etat_apres"] == "REVIEW_REQUIRED"


def test_detail_liste_les_diagnostics_verses(
    client: TestClient, session: Session, settings: Settings, fake: FakeExtraction
) -> None:
    add_reference(session)
    rel = login(client, "relecteur")
    deposer(client, fake, rel, {"ok": dpe_payload()})
    workers.run_until_idle(session_factory(), settings)
    rid = session.query(m.Rapport).one().id
    body = client.get(f"/api/rapports/{rid}", headers=rel).json()
    assert body["statut"] == "COMMITTED"
    (diag,) = body["diagnostics"]
    assert diag["type_diagnostic"] == "DPE" and diag["classe"] == "D"
    assert diag["bien"]["adresse"] == "12 rue des Tilleuls"


# --- Review queue -------------------------------------------------------------------------


def test_file_de_revue_triee_par_impact_puis_anciennete(
    client: TestClient, en_revue: dict[str, int]
) -> None:
    body = client.get("/api/revue", headers=login(client, "relecteur")).json()
    ordre = [(r["id"], r["rang"], r["impact"]) for r in body["rapports"]]
    assert ordre == [(en_revue["g1"], 1, 2), (en_revue["g2"], 2, 2), (en_revue["seul"], 3, 1)]
    assert "le plus de rapports" in body["regle"]
    assert body["rapports"][0]["en_revue_depuis"]


def test_file_de_revue_reservee_aux_relecteurs(
    client: TestClient, en_revue: dict[str, int]
) -> None:
    lect = login(client, "lecteur")
    assert client.get("/api/revue", headers=lect).status_code == 403
    assert client.get(f"/api/revue/{en_revue['g1']}", headers=lect).status_code == 403
    assert client.get("/api/revue/suivant", headers=lect).status_code == 403


def test_ecran_de_revue_type_et_decision(client: TestClient, en_revue: dict[str, int]) -> None:
    rel = login(client, "relecteur")
    rid = en_revue["g1"]
    ecran = client.get(f"/api/revue/{rid}", headers=rel).json()
    (d,) = ecran["desaccords"]
    assert d["champ"] == "diagnostiqueur.raison_sociale" and d["alias_possible"] is True
    assert set(ecran["choix"]) >= {"reference_alias", "reference", "ia_alias", "ia"}

    verrou = client.post(f"/api/revue/{rid}/verrou", headers=rel).json()
    assert verrou == {"verrou_par": "relecteur"}
    body = {
        "decisions": [
            {
                "champ": d["champ"],
                "choix": "reference_alias",
                "valeur_ia": d["valeur_ia"],
                "valeur_reference": d["valeur_reference"],
            }
        ]
    }
    res = client.post(f"/api/revue/{rid}/decisions", json=body, headers=rel).json()
    assert res["propagation_ok"] is True and res["autres_corriges"] == 1
    suivant = client.get("/api/revue/suivant", params={"apres": rid}, headers=rel).json()
    assert suivant == {"rapport_id": en_revue["seul"]}
