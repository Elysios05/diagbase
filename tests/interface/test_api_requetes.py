"""Typed JSON routes of the questions screen (SPEC §7): question, expert mode, refusal,
history, replay, export, schema. Every route is open to the Lecteur role (checked by
``tests/test_nlsql_api.py``); here we check the shape the React screen relies on."""

from __future__ import annotations

from typing import Any

import pytest
from fastapi.testclient import TestClient

from diagbase.api.requetes import (
    Historique,
    RefusRequete,
    ReponseRequete,
    SchemaRequetes,
)
from tests.interface.test_api_detail_revue import login


@pytest.fixture
def lect(client: TestClient, donnees: dict[str, Any]) -> dict[str, str]:
    return login(client, "lecteur")


def test_question_typee(client: TestClient, lect: dict[str, str]) -> None:
    r = client.post(
        "/api/requetes/question", json={"question": "diagnostics à Valbrune"}, headers=lect
    )
    assert r.status_code == 200
    rep = ReponseRequete.model_validate(r.json())
    assert rep.ok and rep.requete_id is not None and rep.reformulation
    assert rep.nb_lignes == len(rep.lignes) == 5
    assert rep.completude.nb_lignes_incompletes >= 1
    # Booleans stay booleans (not 0/1): the screen shows them as "oui" / "non".
    i = rep.colonnes.index("est_valide")
    assert all(isinstance(ligne[i], bool | None) for ligne in rep.lignes)


def test_refus_type_avec_motif_et_sql(
    client: TestClient, lect: dict[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    from diagbase.nlsql import service
    from diagbase.nlsql.translator import Traduction

    monkeypatch.setattr(
        service,
        "translate",
        lambda *a, **k: Traduction(sql="DELETE FROM rapports", reformulation="?", source="mock"),
    )
    r = client.post("/api/requetes/question", json={"question": "tout effacer"}, headers=lect)
    assert r.status_code == 400
    refus = RefusRequete.model_validate(r.json())
    assert refus.motif.startswith("Requête refusée par le garde-fou")
    assert refus.detail == refus.motif and refus.sql == "DELETE FROM rapports"


def test_expert_historique_rejeu_et_export(client: TestClient, lect: dict[str, str]) -> None:
    filtres = [{"colonne": "ville", "operateur": "=", "valeur": "Valbrune"}]
    r = client.post("/api/requetes/expert", json={"filtres": filtres}, headers=lect)
    rep = ReponseRequete.model_validate(r.json())
    assert rep.source == "expert" and rep.nb_lignes == 5

    hist = Historique.model_validate(client.get("/api/requetes/historique", headers=lect).json())
    assert hist.requetes[0].id == rep.requete_id and hist.requetes[0].accepte

    rejeu = client.post(f"/api/requetes/{rep.requete_id}/rejouer", headers=lect)
    assert ReponseRequete.model_validate(rejeu.json()).source == "rejeu"

    csv = client.post(
        "/api/requetes/export?format=csv", json={"requete_id": rep.requete_id}, headers=lect
    )
    assert csv.status_code == 200 and csv.headers["content-type"].startswith("text/csv")
    assert 'filename="diagbase_requete_' in csv.headers["content-disposition"]


def test_rejeu_d_une_requete_d_un_autre_utilisateur_refuse(
    client: TestClient, lect: dict[str, str]
) -> None:
    rel = login(client, "relecteur")
    filtres = [{"colonne": "ville", "operateur": "=", "valeur": "Valbrune"}]
    rid = client.post("/api/requetes/expert", json={"filtres": filtres}, headers=rel).json()[
        "requete_id"
    ]
    assert client.post(f"/api/requetes/{rid}/rejouer", headers=lect).status_code == 404
    export = client.post("/api/requetes/export", json={"requete_id": rid}, headers=lect)
    assert export.status_code == 404
    # An administrator sees and replays everybody's queries.
    adm = login(client, "admin")
    assert client.post(f"/api/requetes/{rid}/rejouer", headers=adm).status_code == 200


def test_schema_type(client: TestClient, lect: dict[str, str]) -> None:
    schema = SchemaRequetes.model_validate(client.get("/api/requetes/schema", headers=lect).json())
    types = {c.nom: c.type for c in schema.colonnes}
    assert types["date_visite"] == "date" and types["est_valide"] == "booleen"
    assert "parmi" in schema.operateurs and schema.limite_max > 0
    assert "Valbrune" in schema.dictionnaire.valeurs["ville"]


def test_openapi_decrit_les_reponses_et_le_refus(client: TestClient) -> None:
    paths = client.get("/openapi.json").json()["paths"]
    question = paths["/api/requetes/question"]["post"]["responses"]
    assert question["200"]["content"]["application/json"]["schema"]["$ref"].endswith(
        "/ReponseRequete"
    )
    assert question["400"]["content"]["application/json"]["schema"]["$ref"].endswith(
        "/RefusRequete"
    )
