"""JSON routes of the secondary review actions used by the React screen: force, correct by
hand, re-extract, reject, decide for a whole cause. Roles and locks are checked server-side."""

from __future__ import annotations

from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from diagbase import models as m
from tests.interface.test_api_detail_revue import en_revue, fake, login

__all__ = ["en_revue", "fake"]  # fixtures re-used from the detail/review tests


def decision_ia(client: TestClient, rid: int, headers: dict[str, str]) -> dict[str, Any]:
    (d,) = client.get(f"/api/revue/{rid}", headers=headers).json()["desaccords"]
    return {"champ": d["champ"], "choix": "ia", "valeur_ia": d["valeur_ia"]}


def test_actions_secondaires_refusees_au_lecteur(
    client: TestClient, en_revue: dict[str, int]
) -> None:
    lect = login(client, "lecteur")
    rid = en_revue["g1"]
    assert client.get("/api/revue/triage", headers=lect).status_code == 403
    for action, body in (
        ("forcer", {"motif": "document conforme"}),
        ("relancer", None),
        ("rejeter", {"motif": "illisible"}),
        ("decisions", {"decisions": []}),
    ):
        r = client.post(f"/api/revue/{rid}/{action}", json=body, headers=lect)
        assert r.status_code == 403, action
    lot = {"champ": "diagnostiqueur.raison_sociale", "choix": "ia"}
    assert client.post("/api/revue/lot", json=lot, headers=lect).status_code == 403
    # An administrator ranks above a reviewer.
    assert client.get("/api/revue/triage", headers=login(client, "admin")).status_code == 200


def test_forcer_exige_le_verrou_et_un_motif(
    client: TestClient, session: Session, en_revue: dict[str, int]
) -> None:
    rel = login(client, "relecteur")
    rid = en_revue["seul"]
    sans_verrou = client.post(f"/api/revue/{rid}/forcer", json={"motif": "conforme"}, headers=rel)
    assert sans_verrou.status_code == 409 and "verrou" in sans_verrou.json()["detail"]

    client.post(f"/api/revue/{rid}/verrou", headers=rel)
    court = client.post(f"/api/revue/{rid}/forcer", json={"motif": "ok"}, headers=rel)
    assert court.status_code == 400 and "motif" in court.json()["detail"]

    res = client.post(
        f"/api/revue/{rid}/forcer", json={"motif": "nom vérifié sur le site"}, headers=rel
    )
    assert res.status_code == 200
    assert res.json()["statut"] == "PARSED" and res.json()["propagation_ok"] is True
    decision = session.query(m.DecisionRevue).filter_by(rapport_id=rid).one()
    assert decision.decision == "validation_forcee"


def test_rejeter_et_relancer(client: TestClient, en_revue: dict[str, int]) -> None:
    rel = login(client, "relecteur")
    court = client.post(f"/api/revue/{en_revue['g1']}/rejeter", json={"motif": " "}, headers=rel)
    assert court.status_code == 400 and court.json()["detail"].startswith("Indiquez le motif")

    rejet = client.post(
        f"/api/revue/{en_revue['g1']}/rejeter", json={"motif": "doublon"}, headers=rel
    )
    assert rejet.json()["statut"] == "REJECTED"
    relance = client.post(f"/api/revue/{en_revue['g2']}/relancer", headers=rel)
    assert relance.json()["statut"] == "DISCOVERED"


def test_rejet_refuse_si_un_collegue_a_le_verrou(
    client: TestClient, en_revue: dict[str, int]
) -> None:
    rid = en_revue["g1"]
    client.post(f"/api/revue/{rid}/verrou", headers=login(client, "admin"))
    rel = login(client, "relecteur")
    r = client.post(f"/api/revue/{rid}/rejeter", json={"motif": "doublon"}, headers=rel)
    assert r.status_code == 409 and "admin" in r.json()["detail"]
    assert client.post(f"/api/revue/{rid}/relancer", headers=rel).status_code == 409


def test_ecran_dit_quels_champs_se_corrigent_a_la_main(
    client: TestClient, en_revue: dict[str, int]
) -> None:
    rel = login(client, "relecteur")
    champs = {
        c["champ"]: c
        for c in client.get(f"/api/revue/{en_revue['g1']}", headers=rel).json()["champs"]
    }
    assert champs["type_diagnostic"]["modifiable"] is False
    assert champs["resultat.consommation_energie"]["modifiable"] is False  # a measure
    assert champs["diagnostiqueur.raison_sociale"]["modifiable"] is True
    assert champs["bien.surface"]["modifiable"] is True


@pytest.mark.parametrize(
    ("champ", "valeur", "attendu"),
    [
        ("type_diagnostic", "AMIANTE", "ne se corrige pas"),
        ("bien.ville", "  ", "Saisissez une valeur"),
        (
            "bien.annee_construction",
            "mille neuf cent",
            "valeur invalide pour bien.annee_construction",
        ),
    ],
)
def test_correction_manuelle_refusee(
    client: TestClient, en_revue: dict[str, int], champ: str, valeur: str, attendu: str
) -> None:
    rel = login(client, "relecteur")
    rid = en_revue["seul"]
    client.post(f"/api/revue/{rid}/verrou", headers=rel)
    body = {
        "decisions": [
            decision_ia(client, rid, rel),
            {"champ": champ, "choix": "manuel", "valeur_saisie": valeur},
        ]
    }
    r = client.post(f"/api/revue/{rid}/decisions", json=body, headers=rel)
    assert r.status_code == 400 and attendu in r.json()["detail"]


def test_correction_manuelle_appliquee(
    client: TestClient, session: Session, en_revue: dict[str, int]
) -> None:
    rel = login(client, "relecteur")
    rid = en_revue["seul"]
    client.post(f"/api/revue/{rid}/verrou", headers=rel)
    body = {
        "decisions": [
            decision_ia(client, rid, rel),
            {"champ": "bien.annee_construction", "choix": "manuel", "valeur_saisie": "1962"},
        ]
    }
    r = client.post(f"/api/revue/{rid}/decisions", json=body, headers=rel)
    assert r.status_code == 200 and r.json()["decisions"] == 2
    session.expire_all()
    rapport = session.get(m.Rapport, rid)
    assert rapport is not None and rapport.json_extrait is not None
    assert rapport.json_extrait["bien"]["annee_construction"] == 1962


def test_triage_puis_decision_pour_toute_une_cause(
    client: TestClient, en_revue: dict[str, int]
) -> None:
    rel = login(client, "relecteur")
    client.post(f"/api/revue/{en_revue['g2']}/verrou", headers=login(client, "admin"))
    triage = client.get("/api/revue/triage", headers=rel).json()
    groupe = triage["groupes"][0]
    assert groupe["nb"] == 2 and groupe["verrouilles"] == 1
    assert sorted(groupe["rapports"]) == sorted([en_revue["g1"], en_revue["g2"]])

    cause = {k: groupe[k] for k in ("champ", "valeur_ia", "valeur_reference")}
    manuel = client.post("/api/revue/lot", json={**cause, "choix": "manuel"}, headers=rel)
    assert manuel.status_code == 400

    res = client.post("/api/revue/lot", json={**cause, "choix": "ia"}, headers=rel).json()
    assert res["traites"] == 1 and res["verrouilles_ignores"] == 1
    assert "en cours de revue par un collègue" in res["message"]

    # The colleague's report stays in the queue: applying again treats nothing.
    encore = client.post("/api/revue/lot", json={**cause, "choix": "ia"}, headers=rel).json()
    assert encore["traites"] == 0 and encore["verrouilles_ignores"] == 1
