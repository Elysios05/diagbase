"""Issues #73, #75 and #76: silent-worker alert on the dashboard, its delay in the
administration settings (journaled), and the cadastral reference as a standardisable field
(guarded like the review aliases: two different parcels need a reason)."""

from __future__ import annotations

from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from diagbase import models as m
from diagbase.models import utcnow
from diagbase.pipeline.alerte import DELAI_KEY, alert_delay_minutes
from diagbase.pipeline.workers import HEARTBEAT_KEY
from diagbase.quality.aliases import Alias


def login(client: TestClient, who: str) -> dict[str, str]:
    r = client.post("/api/connexion", json={"login": who, "mot_de_passe": who})
    return {"Authorization": f"Bearer {r.json()['jeton']}"}


def _battement(session: Session, il_y_a: timedelta, cle: str = HEARTBEAT_KEY) -> None:
    session.merge(m.Parametre(cle=cle, valeur=(utcnow() - il_y_a).isoformat()))
    session.commit()


# --- Silent-worker alert (#75) ---------------------------------------------------------


def test_tableau_signale_un_worker_jamais_vu(client: TestClient) -> None:
    body = client.get("/api/tableau-de-bord", headers=login(client, "lecteur")).json()
    assert body["alerte_worker_delai_minutes"] == 5
    [alerte] = body["alertes_workers"]
    assert alerte["dernier_battement"] is None and alerte["silence_secondes"] is None
    assert alerte["message"].startswith("Aucun worker n'a encore donné signe de vie")


def test_tableau_sans_alerte_quand_le_worker_bat(client: TestClient, session: Session) -> None:
    _battement(session, timedelta(seconds=20))
    body = client.get("/api/tableau-de-bord", headers=login(client, "lecteur")).json()
    assert body["alertes_workers"] == []


def test_tableau_signale_un_worker_silencieux(client: TestClient, session: Session) -> None:
    _battement(session, timedelta(seconds=20))
    _battement(session, timedelta(minutes=12), f"{HEARTBEAT_KEY}:extraction-2")
    body = client.get("/api/tableau-de-bord", headers=login(client, "lecteur")).json()
    [alerte] = body["alertes_workers"]
    assert alerte["worker"] == "extraction-2"
    assert 12 * 60 <= alerte["silence_secondes"] < 13 * 60
    assert alerte["message"] == (
        "Le worker « extraction-2 » ne donne plus signe de vie depuis 12 minutes "
        "(seuil : 5 minutes)."
    )


# --- Delay in the settings (#75, #76) -------------------------------------------------


def test_delai_lu_ecrit_journalise_et_applique(client: TestClient, session: Session) -> None:
    adm = login(client, "admin")
    assert (
        client.get("/api/admin/parametres", headers=adm).json()["alerte_worker_delai_minutes"] == 5
    )
    r = client.put(
        "/api/admin/alerte-worker", json={"alerte_worker_delai_minutes": 15}, headers=adm
    )
    assert r.status_code == 200 and r.json() == {"alerte_worker_delai_minutes": 15}

    session.expire_all()
    assert alert_delay_minutes(session) == 15
    assert session.get(m.Parametre, DELAI_KEY) is not None
    entree = session.scalars(
        select(m.Journal).where(m.Journal.evenement == "configuration").order_by(m.Journal.id)
    ).all()[-1]
    assert entree.detail == "délai d'alerte worker silencieux : 5 → 15 minutes"
    assert (
        client.get("/api/admin/parametres", headers=adm).json()["alerte_worker_delai_minutes"] == 15
    )

    # The dashboard now tolerates a 12-minute silence.
    _battement(session, timedelta(minutes=12))
    body = client.get("/api/tableau-de-bord", headers=adm).json()
    assert body["alertes_workers"] == [] and body["alerte_worker_delai_minutes"] == 15


@pytest.mark.parametrize("valeur", [0, -3, 1441])
def test_delai_hors_bornes_refuse_en_francais(client: TestClient, valeur: int) -> None:
    r = client.put(
        "/api/admin/alerte-worker",
        json={"alerte_worker_delai_minutes": valeur},
        headers=login(client, "admin"),
    )
    assert r.status_code == 400
    assert r.json()["detail"] == "Le délai doit être compris entre 1 et 1440 minutes."


# --- Cadastral reference standardisable (#73) ------------------------------------------


def _bien(session: Session, n: int, cadastre: str) -> m.Bien:
    b = m.Bien(
        adresse=f"{n} allée des Essais",
        adresse_normalisee=f"{n} allee des essais",
        code_postal="99001",
        reference_cadastrale=cadastre,
        cle_identite=f"essai-{n}",
    )
    session.add(b)
    session.flush()
    return b


def test_reference_cadastrale_apercu_puis_application(client: TestClient, session: Session) -> None:
    for n, ref in enumerate(["kb-0298", "KB-0298", "KB 0298", "MH 0019"]):
        _bien(session, n, ref)
    session.commit()
    adm = login(client, "admin")
    assert (
        "bien.reference_cadastrale"
        in client.get("/api/admin/standardisation", headers=adm).json()["champs"]
    )

    corps = {"champ": "bien.reference_cadastrale", "variante": "kb-0298", "canonique": "KB 0298"}
    apercu = client.post("/api/admin/standardiser", json=corps, headers=adm).json()
    assert apercu == {
        "champ": "bien.reference_cadastrale",
        "lignes_concernees": 2,
        "applique": False,
    }
    fait = client.post(
        "/api/admin/standardiser", json={**corps, "appliquer": True}, headers=adm
    ).json()
    assert fait["applique"] is True and fait["lignes_concernees"] == 2

    session.expire_all()
    refs = sorted(b.reference_cadastrale or "" for b in session.scalars(select(m.Bien)))
    assert refs == ["KB 0298", "KB 0298", "KB 0298", "MH 0019"]


def test_deux_parcelles_differentes_exigent_un_motif(client: TestClient, session: Session) -> None:
    _bien(session, 1, "MH 0019")
    session.commit()
    adm = login(client, "admin")
    corps = {
        "champ": "bien.reference_cadastrale",
        "variante": "MH 0019",
        "canonique": "SV 0306",
        "appliquer": True,
    }
    r = client.post("/api/admin/standardiser", json=corps, headers=adm)
    assert r.status_code == 409
    assert "deux références cadastrales différentes" in r.json()["detail"]
    session.expire_all()
    assert session.scalars(select(m.Bien.reference_cadastrale)).one() == "MH 0019"

    r = client.post(
        "/api/admin/standardiser",
        json={**corps, "motif_confirmation": "parcelle renumérotée après division"},
        headers=adm,
    )
    assert r.status_code == 200 and r.json()["lignes_concernees"] == 1
    session.expire_all()
    assert session.scalars(select(m.Bien.reference_cadastrale)).one() == "SV 0306"
    assert session.scalars(select(Alias).where(Alias.champ == "bien.reference_cadastrale")).one()
    details = session.scalars(
        select(m.Journal.detail).where(m.Journal.evenement == "standardisation")
    ).all()
    assert any("motif : parcelle renumérotée après division" in d for d in details)
