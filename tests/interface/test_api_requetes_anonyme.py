"""Issue #135, point 2: an anonymous visitor has no query history.

Every visitor shares the login "anonyme": their queries are not kept, the history is empty, and
nothing can be replayed or exported by number. Asking, filtering and exporting from the question
or the filters still work."""

from __future__ import annotations

from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from diagbase import models as m
from diagbase.api.requetes import SANS_HISTORIQUE, ReponseRequete
from tests.interface.test_api_detail_revue import login

FILTRES = [{"colonne": "ville", "operateur": "=", "valeur": "Valbrune"}]


@pytest.fixture
def anonyme(client: TestClient, donnees: dict[str, Any]) -> dict[str, str]:
    client.cookies.clear()
    return {}


def _nb_requetes(session: Session) -> int:
    session.expire_all()
    return session.scalar(select(func.count()).select_from(m.RequeteJournal)) or 0


def test_question_et_expert_sans_enregistrement(
    client: TestClient, anonyme: dict[str, str], session: Session
) -> None:
    avant = _nb_requetes(session)
    q = client.post("/api/requetes/question", json={"question": "diagnostics à Valbrune"})
    assert q.status_code == 200
    assert ReponseRequete.model_validate(q.json()).requete_id is None
    e = client.post("/api/requetes/expert", json={"filtres": FILTRES})
    rep = ReponseRequete.model_validate(e.json())
    assert rep.nb_lignes == 5 and rep.requete_id is None
    assert _nb_requetes(session) == avant


def test_historique_vide_meme_si_un_ancien_anonyme_existe(
    client: TestClient, anonyme: dict[str, str], session: Session
) -> None:
    session.add(
        m.RequeteJournal(utilisateur="anonyme", question="ancienne", accepte=True, sql="SELECT 1")
    )
    session.commit()
    r = client.get("/api/requetes/historique")
    assert r.status_code == 200 and r.json() == {"requetes": []}


def test_rejeu_et_export_par_numero_refuses(
    client: TestClient, anonyme: dict[str, str], session: Session
) -> None:
    row = m.RequeteJournal(utilisateur="anonyme", question="q", accepte=True, sql="SELECT 1")
    session.add(row)
    session.commit()
    rejeu = client.post(f"/api/requetes/{row.id}/rejouer")
    assert rejeu.status_code == 403 and rejeu.json()["detail"] == SANS_HISTORIQUE
    export = client.post("/api/requetes/export", json={"requete_id": row.id})
    assert export.status_code == 403 and export.json()["detail"] == SANS_HISTORIQUE


def test_export_depuis_la_question_ou_les_filtres(
    client: TestClient, anonyme: dict[str, str], session: Session
) -> None:
    avant = _nb_requetes(session)
    csv = client.post("/api/requetes/export?format=csv", json={"filtres": FILTRES})
    assert csv.status_code == 200 and csv.headers["content-type"].startswith("text/csv")
    q = client.post("/api/requetes/export?format=csv", json={"question": "diagnostics à Valbrune"})
    assert q.status_code == 200
    assert _nb_requetes(session) == avant


def test_un_compte_garde_son_historique(client: TestClient, donnees: dict[str, Any]) -> None:
    lect = login(client, "lecteur")
    rep = client.post("/api/requetes/expert", json={"filtres": FILTRES}, headers=lect).json()
    assert rep["requete_id"] is not None
    hist = client.get("/api/requetes/historique", headers=lect).json()["requetes"]
    assert hist[0]["id"] == rep["requete_id"]
