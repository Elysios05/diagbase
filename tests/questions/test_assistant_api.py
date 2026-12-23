"""``POST /api/assistant``: the 30 reference questions, sources, roles, written answers."""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient

from diagbase import models as m
from diagbase.api import assistant
from diagbase.assistant.guide import decouper_guide
from diagbase.assistant.passages import (
    FiltresPassages,
    PassageMemoire,
    PassagesEnMemoire,
    RecherchePassagesBase,
)
from diagbase.assistant.redaction import Redacteur, SourceNumerotee
from diagbase.auth import CurrentUser, current_user, declared_role
from diagbase.nlsql.service import Reponse
from tests.questions.jeu_assistant import AIDE, DOCUMENTS, GUIDE, NON_TROUVEES, PASSAGES, SQL
from tests.test_nlsql_executor import donnees  # noqa: F401  (fixture)


def _app(
    redacteur: Redacteur | None = None, passages: list[PassageMemoire] | None = None
) -> FastAPI:
    app = FastAPI()
    app.include_router(assistant.router)
    recherche = PassagesEnMemoire(PASSAGES if passages is None else passages)
    sections = decouper_guide(GUIDE)
    app.dependency_overrides[assistant.get_recherche_passages] = lambda: recherche
    app.dependency_overrides[assistant.get_sections_guide] = lambda: sections
    app.dependency_overrides[assistant.get_redacteur] = lambda: redacteur
    return app


@pytest.fixture
def api(engine, donnees) -> Iterator[TestClient]:  # noqa: F811
    with TestClient(_app()) as c:
        yield c


def _ask(client: TestClient, question: str, **extra: Any) -> dict[str, Any]:
    r = client.post("/api/assistant", json={"question": question, **extra})
    assert r.status_code == 200, r.text
    return r.json()


def _a_une_source(body: dict[str, Any]) -> bool:
    if body["route"] == "sql":
        return bool(body["requete"] and body["requete"]["sql"])
    return bool(body["sources"]) and all(s["lien"] for s in body["sources"])


def test_endpoint_declares_lecteur():
    routes = [r for r in assistant.router.routes if isinstance(r, APIRoute)]
    assert [r.path for r in routes] == ["/api/assistant"]
    assert declared_role(routes[0].dependant) == m.Role.LECTEUR


def test_reference_set_of_30_questions(api):
    """Acceptance criterion of #133: right route and right source for ≥ 90 %, and no answer
    without a source."""
    assert len(AIDE) == len(DOCUMENTS) == len(SQL) == 10
    bons: list[bool] = []
    for question, route, ancre in AIDE:
        body = _ask(api, question)
        first = body["sources"][0] if body["sources"] else {}
        bons.append(body["route"] == route and first.get("lien") == f"/aide#{ancre}")
        assert not body["trouve"] or _a_une_source(body), question
    for question, route, (rapport, page) in DOCUMENTS:
        body = _ask(api, question)
        first = body["sources"][0] if body["sources"] else {}
        bons.append(
            body["route"] == route
            and (first.get("rapport_id"), first.get("page")) == (rapport, page)
        )
        assert not body["trouve"] or _a_une_source(body), question
    for question in SQL:
        body = _ask(api, question)
        bons.append(body["route"] == "sql" and body["trouve"] and _a_une_source(body))
        assert not body["trouve"] or _a_une_source(body), question
    taux = sum(bons) / len(bons)
    print(f"jeu de 30 questions : {sum(bons)}/30")
    assert taux >= 0.9, f"{sum(bons)}/30"


def test_document_answer_without_key(api):
    body = _ask(api, "Que dit le rapport n° 12 sur les combles isolés ?")
    assert body["route"] == "documents" and body["mode"] == "extraits" and body["trouve"]
    assert body["raison"] == "la question cite le rapport n° 12"
    assert len(body["sources"]) <= 3
    src = body["sources"][0]
    assert src["titre"] == "Rapport n° 12, page 3"
    assert src["lien"] == "/rapports/12?page=3&passage=1"
    assert src["type"] == "passage" and src["passage_id"] == 1
    assert [src["extrait"][d:f] for d, f in src["surlignes"]] == ["Combles", "isolation", "combles"]
    assert body["phrases"] == [] and body["requete"] is None


@pytest.mark.parametrize("question", NON_TROUVEES)
def test_nothing_found_means_no_answer(api, question):
    body = _ask(api, question)
    assert body["route"] == "documents"
    assert not body["trouve"] and body["sources"] == []
    assert body["message"].startswith("Je ne trouve pas cette information dans")


def test_help_not_found(api):
    body = _ask(api, "Comment piloter un hélicoptère ?")
    assert body["route"] == "aide" and not body["trouve"]
    assert (
        body["message"] == "Je ne trouve pas de réponse à cette question dans le guide utilisateur."
    )


def test_sql_route_returns_the_query_answer(api):
    body = _ask(api, "Combien de DPE F ou G ?")
    assert body["route"] == "sql" and body["mode"] == "sql"
    assert body["requete"]["lignes"] == [[2]]
    assert body["requete"]["sql"].endswith("LIMIT 500")
    assert body["message"] == body["requete"]["reformulation"]
    assert body["refus"] is None


def test_sql_refusal_is_passed_on(api, monkeypatch):
    def refus(*args: Any, **kwargs: Any) -> Reponse:
        return Reponse(
            ok=False, sql="DELETE FROM x", reformulation=None, source="mock", motif="Non."
        )

    monkeypatch.setattr("diagbase.assistant.service.ask", refus)
    body = _ask(api, "Combien de DPE ?")
    assert not body["trouve"] and body["message"] == "Non."
    assert body["refus"]["sql"] == "DELETE FROM x" and body["requete"] is None


def test_user_can_force_the_route(api):
    body = _ask(api, "Combien de DPE ?", route="aide")
    assert body["route"] == "aide" and body["raison"] == "route choisie par l'utilisateur"
    assert _ask(api, "Combien de DPE ?", route="sql")["raison"].startswith("la question demande")


def test_empty_question_is_refused(api):
    assert api.post("/api/assistant", json={"question": ""}).status_code == 422
    body = _ask(api, "   ")
    assert not body["trouve"] and body["message"] == "Posez une question."


def test_review_link_only_for_a_relecteur(engine, session):
    session.add(
        m.Rapport(
            id=900,
            fichier_source="synthetique.pdf",
            chemin_stockage="x",
            empreinte_sha256="0" * 64,
            depose_par="relecteur",
            statut=m.Statut.REVIEW_REQUIRED,
        )
    )
    session.commit()
    app = _app(passages=[PassageMemoire(50, 900, 2, "Combles non isolés.")])
    question = {"question": "Que dit le rapport 900 sur les combles ?"}
    with TestClient(app) as c:
        lien = c.post("/api/assistant", json=question).json()["sources"][0]["lien"]
        assert lien == "/rapports/900?page=2&passage=50"
        app.dependency_overrides[current_user] = lambda: CurrentUser(
            "relecteur", "Relecteur", m.Role.RELECTEUR, authentifie=True
        )
        lien = c.post("/api/assistant", json=question).json()["sources"][0]["lien"]
        assert lien == "/revue/900?page=2&passage=50"


class FauxRedacteur:
    def __init__(self, texte: str | Exception) -> None:
        self.texte = texte
        self.recu: list[SourceNumerotee] = []

    def __call__(self, question: str, sources: list[SourceNumerotee]) -> str:
        self.recu = sources
        if isinstance(self.texte, Exception):
            raise self.texte
        return self.texte


def test_written_answer_keeps_only_cited_sentences(engine):
    faux = FauxRedacteur(
        "Les combles sont isolés en laine de verre sur 20 cm [1]. Le logement est donc bien isolé."
    )
    with TestClient(_app(faux)) as c:
        body = _ask(c, "Que dit le rapport n° 12 sur l'isolation ?")
    assert body["mode"] == "redige" and body["trouve"]
    # ``lignes``: lines of the table cited, combined answers only (#220); empty here.
    assert body["phrases"] == [
        {
            "texte": "Les combles sont isolés en laine de verre sur 20 cm.",
            "citations": [1],
            "lignes": [],
        }
    ]
    assert body["message"] == "Les combles sont isolés en laine de verre sur 20 cm."
    assert body["phrases_retirees"] == 1
    assert body["sources"]  # sources are always returned with the sentences
    assert faux.recu[0].texte.startswith("Combles perdus")


@pytest.mark.parametrize(
    "texte", ["Rien de cité ici.", "AUCUNE_REPONSE", RuntimeError("panne du fournisseur")]
)
def test_written_answer_falls_back_to_the_sources(engine, texte):
    with TestClient(_app(FauxRedacteur(texte))) as c:
        body = _ask(c, "Comment exporter les résultats ?")
    assert body["mode"] == "extraits" and body["trouve"] and body["phrases"] == []
    assert body["sources"][0]["lien"] == "/aide#exporter-les-résultats"


def test_writer_not_called_without_sources(engine):
    faux = FauxRedacteur("Inventé [1].")
    with TestClient(_app(faux)) as c:
        body = _ask(c, "Que disent les documents sur l'ascenseur ?")
    assert not body["trouve"] and faux.recu == []


def test_default_dependencies(settings):
    lecteur = CurrentUser("lecteur", "Lecteur", m.Role.LECTEUR)
    recherche = assistant.get_recherche_passages(lecteur)
    assert isinstance(recherche, RecherchePassagesBase) and recherche.role == m.Role.LECTEUR
    assert recherche(None, "combles", 3, FiltresPassages()) == []
    assert assistant.get_sections_guide()
    assert assistant.get_redacteur() is None


def test_fallback_question_tries_the_guide_when_documents_have_nothing(api):
    body = _ask(api, "douze caractères au moins ?")
    assert body["route"] == "aide" and body["trouve"]
    assert body["raison"] == "rien trouvé dans les documents : recherche dans le guide utilisateur"
    assert body["message"].startswith("Je ne trouve pas cette information dans les documents.")
    assert body["sources"][0]["lien"] == "/aide#changer-de-mot-de-passe"
    # A question explicitly about the documents never falls back to the guide.
    assert not _ask(api, "Que disent les documents sur le mot de passe ?")["trouve"]
