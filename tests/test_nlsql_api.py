"""HTTP API for natural-language / expert queries (SPEC §7, §8)."""

from __future__ import annotations

import io
from collections.abc import Iterator

import pytest
from fastapi import FastAPI
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient
from openpyxl import load_workbook
from sqlalchemy import select

from diagbase import models as m
from diagbase.api import requetes
from diagbase.auth import declared_role
from tests.test_nlsql_executor import donnees  # noqa: F401  (fixture)


@pytest.fixture
def api(engine, donnees) -> Iterator[TestClient]:  # noqa: F811
    app = FastAPI()
    app.include_router(requetes.router)
    with TestClient(app) as c:
        yield c


def _connecte(login: str = "lea") -> dict[str, str]:
    """A logged-in reader: an anonymous visitor's queries are not logged (issue #135)."""
    from diagbase.config import get_settings
    from diagbase.security import sign_token

    return {"Authorization": f"Bearer {sign_token({'sub': login}, get_settings().secret_key)}"}


def test_every_endpoint_declares_lecteur():
    routes = [r for r in requetes.router.routes if isinstance(r, APIRoute)]
    assert {r.path for r in routes} == {
        "/api/requetes/question",
        "/api/requetes/expert",
        "/api/requetes/export",
        "/api/requetes/schema",
        "/api/requetes/historique",
        "/api/requetes/suggestions",
        "/api/requetes/{requete_id}/rejouer",
    }
    for route in routes:
        assert declared_role(route.dependant) == m.Role.LECTEUR, route.path


def test_question(api, session):
    r = api.post(
        "/api/requetes/question",
        json={"question": "Combien de DPE F ou G ?"},
        headers=_connecte(),
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["lignes"] == [[2]]
    assert body["colonnes"] == ["nombre"]
    assert body["source"] == "mock"
    assert "F ou G" in body["reformulation"]
    assert body["sql"].endswith("LIMIT 500")
    assert body["nb_lignes"] == 1 and body["tronque"] is False
    assert body["completude"] == {
        "nb_lignes_incompletes": 0,
        "colonnes_avec_vides": [],
        "detail_colonnes": [],
    }
    row = session.scalars(select(m.RequeteJournal)).one()
    assert row.accepte and row.utilisateur == "lea"


def test_question_rows_and_completude(api):
    r = api.post("/api/requetes/question", json={"question": "diagnostics à Valbrune"})
    body = r.json()
    assert body["nb_lignes"] == 5
    assert "date_visite" in body["colonnes"]
    assert body["completude"]["nb_lignes_incompletes"] >= 1
    assert "lot" in body["completude"]["colonnes_avec_vides"]


def test_question_refused(api, session, monkeypatch):
    from diagbase.nlsql import service
    from diagbase.nlsql.translator import Traduction

    monkeypatch.setattr(
        service,
        "translate",
        lambda *a, **k: Traduction(
            sql="SELECT * FROM v_diagnostics_complets; DROP TABLE rapports",
            reformulation="?",
            source="mock",
        ),
    )
    r = api.post("/api/requetes/question", json={"question": "tout effacer"}, headers=_connecte())
    assert r.status_code == 400
    body = r.json()
    assert "Une seule instruction" in body["motif"]
    assert body["detail"] == body["motif"]
    row = session.scalars(select(m.RequeteJournal)).one()
    assert not row.accepte and row.motif_refus == body["motif"]


def test_question_validation(api):
    assert api.post("/api/requetes/question", json={"question": ""}).status_code == 422
    assert api.post("/api/requetes/question", json={}).status_code == 422


def test_expert(api):
    r = api.post(
        "/api/requetes/expert",
        json={
            "filtres": [
                {"colonne": "type_diagnostic", "operateur": "=", "valeur": "DPE"},
                {"colonne": "classe", "operateur": "parmi", "valeur": ["F", "G"]},
            ],
            "colonnes": ["classe", "ville"],
            "tri": [{"colonne": "classe", "sens": "asc"}],
            "limite": 10,
        },
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["lignes"] == [["F", "Valbrune"], ["G", "Valbrune"]]
    assert body["source"] == "expert"
    assert body["sql"].endswith("LIMIT 10")


def test_expert_errors(api):
    r = api.post(
        "/api/requetes/expert",
        json={"filtres": [{"colonne": "mot_de_passe_hash", "operateur": "=", "valeur": "x"}]},
    )
    assert r.status_code == 400
    assert "Colonne inconnue" in r.json()["motif"]
    r = api.post(
        "/api/requetes/expert",
        json={"filtres": [{"colonne": "ville", "operateur": "; DROP", "valeur": "x"}]},
    )
    assert r.status_code == 422


def test_export_csv(api):
    r = api.post("/api/requetes/export?format=csv", json={"question": "DPE à Valbrune"})
    assert r.status_code == 200, r.text
    assert r.headers["content-type"].startswith("text/csv")
    assert "attachment" in r.headers["content-disposition"]
    assert ".csv" in r.headers["content-disposition"]
    text = r.content.decode("utf-8-sig")
    lines = [x for x in text.strip().splitlines() if not x.startswith("# ")]
    assert lines[0].startswith("diagnostic_id;type_diagnostic;")
    assert len(lines) == 3


def test_export_xlsx_expert(api):
    r = api.post(
        "/api/requetes/export?format=xlsx",
        json={"filtres": [{"colonne": "ville", "operateur": "=", "valeur": "Port-Sérac"}]},
    )
    assert r.status_code == 200, r.text
    assert "spreadsheetml" in r.headers["content-type"]
    assert ".xlsx" in r.headers["content-disposition"]
    ws = load_workbook(io.BytesIO(r.content)).active
    assert ws["A1"].value == "diagnostic_id" and ws["A1"].font.bold
    assert ws.max_row == 4


def test_export_errors(api):
    assert api.post("/api/requetes/export", json={}).status_code == 400
    assert api.post("/api/requetes/export?format=pdf", json={"question": "x"}).status_code == 422
    r = api.post(
        "/api/requetes/export",
        json={"filtres": [{"colonne": "inconnue", "operateur": "=", "valeur": 1}]},
    )
    assert r.status_code == 400 and "Colonne inconnue" in r.json()["motif"]


def test_schema(api):
    r = api.get("/api/requetes/schema")
    assert r.status_code == 200
    body = r.json()
    assert body["vue"] == "v_diagnostics_complets"
    noms = [c["nom"] for c in body["colonnes"]]
    assert "expire_dans_jours" in noms and "mot_de_passe_hash" not in noms
    types = {c["nom"]: c["type"] for c in body["colonnes"]}
    assert types["est_valide"] == "booleen" and types["date_visite"] == "date"
    assert types["score_qualite"] == "nombre" and types["ville"] == "texte"
    assert "parmi" in body["operateurs"]
    assert body["dictionnaire"]["valeurs"]["ville"] == ["Port-Sérac", "Valbrune"]
    assert body["limite_max"] == 500


def test_authenticated_user_is_logged(api, session, settings):
    from diagbase.auth import COOKIE_NAME
    from diagbase.security import sign_token

    token = sign_token({"sub": "lecteur"}, settings.secret_key)
    api.cookies.set(COOKIE_NAME, token)
    r = api.post("/api/requetes/question", json={"question": "DPE"})
    assert r.status_code == 200
    assert session.scalars(select(m.RequeteJournal)).one().utilisateur == "lecteur"
