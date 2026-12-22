"""Typed JSON routes of the questions screen (SPEC §7): question, expert mode, refusal,
history, replay, export, schema. Every route is open to the Lecteur role (checked by
``tests/test_nlsql_api.py``); here we check the shape the React screen relies on."""

from __future__ import annotations

from typing import Any

import pytest
from fastapi.testclient import TestClient

from diagbase.api.colonnes import libelle_colonne
from diagbase.api.requetes import (
    Historique,
    RefusRequete,
    ReponseRequete,
    SchemaRequetes,
    Suggestions,
)
from diagbase.domaines.immobilier.colonnes import COLUMN_LABELS as LIBELLES_COLONNES
from diagbase.views import VIEW_COLUMNS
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
    from diagbase.nlsql.moteur import Traduction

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


def test_completude_detail_colonnes_declare(client: TestClient, lect: dict[str, str]) -> None:
    r = client.post(
        "/api/requetes/question", json={"question": "diagnostics à Valbrune"}, headers=lect
    )
    rep = ReponseRequete.model_validate(r.json())
    detail = rep.completude.detail_colonnes
    assert detail, "la clé du moteur ne doit plus être filtrée"
    assert {d.colonne for d in detail} == set(rep.completude.colonnes_avec_vides)
    assert all(d.nb_lignes == rep.nb_lignes and 0 < d.pourcentage <= 100 for d in detail)


def test_suggestions_valeurs_et_questions(client: TestClient, lect: dict[str, str]) -> None:
    r = client.get("/api/requetes/suggestions", params={"q": "diagnostics à Valb"}, headers=lect)
    assert r.status_code == 200
    out = Suggestions.model_validate(r.json()).suggestions
    ville = next(s for s in out if s.type == "valeur" and s.texte == "Valbrune")
    assert ville.colonne == "ville" and ville.remplacement == "diagnostics à Valbrune"
    assert all(s.type in ("valeur", "alias", "question") for s in out)


def test_suggestions_rien_sous_deux_lettres(client: TestClient, lect: dict[str, str]) -> None:
    for q in ("", "v", "diagnostics v"):
        r = client.get("/api/requetes/suggestions", params={"q": q}, headers=lect)
        assert r.status_code == 200 and r.json() == {"suggestions": []}


def test_suggestions_dictionnaire_en_cache(
    client: TestClient, lect: dict[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    from diagbase.api import requetes

    requetes.vider_cache_dictionnaire()
    appels: list[int] = []
    vrai = requetes.build_value_dictionary

    def compte(session: Any, **kwargs: Any) -> dict[str, Any]:
        appels.append(1)
        return vrai(session, **kwargs)

    monkeypatch.setattr(requetes, "build_value_dictionary", compte)
    for q in ("val", "valb", "valbr"):
        client.get("/api/requetes/suggestions", params={"q": q}, headers=lect)
    assert len(appels) == 1
    # Past the delay, the dictionary is read again.
    monkeypatch.setattr(requetes, "DICTIONNAIRE_TTL_S", -1.0)
    client.get("/api/requetes/suggestions", params={"q": "valb"}, headers=lect)
    assert len(appels) == 2
    requetes.vider_cache_dictionnaire()


# --- French headings and expert limits (#24) ----------------------------------------------


def test_chaque_colonne_de_la_vue_a_un_libelle_ecrit_a_la_main() -> None:
    assert set(LIBELLES_COLONNES) == set(VIEW_COLUMNS)
    for nom, libelle in LIBELLES_COLONNES.items():
        assert libelle.strip() and "_" not in libelle, nom
        assert libelle[0].isupper() or libelle[0].isdigit(), nom


def test_schema_donne_le_libelle_de_chaque_colonne(
    client: TestClient, lect: dict[str, str]
) -> None:
    schema = SchemaRequetes.model_validate(client.get("/api/requetes/schema", headers=lect).json())
    assert len(schema.colonnes) == len(VIEW_COLUMNS)
    libelles = {c.nom: c.libelle for c in schema.colonnes}
    assert libelles["annee_construction"] == "Année de construction"
    assert libelles["date_visite"] == "Date de visite"
    assert schema.max_filtres == 6


def test_reponse_donne_un_libelle_pour_chaque_colonne(
    client: TestClient, lect: dict[str, str]
) -> None:
    r = client.post(
        "/api/requetes/question", json={"question": "diagnostics à Valbrune"}, headers=lect
    )
    rep = ReponseRequete.model_validate(r.json())
    cites = [*rep.colonnes, *rep.completude.colonnes_avec_vides]
    cites += [d.colonne for d in rep.completude.detail_colonnes]
    for nom in cites:
        assert nom in rep.libelles, nom
        assert rep.libelles[nom] == LIBELLES_COLONNES[nom]


def test_colonne_calculee_lisible() -> None:
    assert libelle_colonne("nb") == "Nombre"
    assert libelle_colonne("nb_diagnostics") == "Nombre de diagnostics"
    assert libelle_colonne("moyenne_score") == "Moyenne score"
    assert libelle_colonne("") == "Colonne sans nom"


def test_expert_au_plus_six_filtres(client: TestClient, lect: dict[str, str]) -> None:
    filtre = {"colonne": "ville", "operateur": "=", "valeur": "Valbrune"}
    ok = client.post("/api/requetes/expert", json={"filtres": [filtre] * 6}, headers=lect)
    assert ok.status_code == 200
    for route in ("/api/requetes/expert", "/api/requetes/export"):
        r = client.post(route, json={"filtres": [filtre] * 7}, headers=lect)
        assert r.status_code == 400, route
        assert RefusRequete.model_validate(r.json()).motif.startswith("6 filtres au plus")
