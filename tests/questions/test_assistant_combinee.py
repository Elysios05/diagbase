"""Combined answers (issue #220): SQL first, then the passages of the documents kept by SQL,
then a written answer that only uses the table and the passages. Real SQLite base, real guard,
real passage search; AI mocked, no network."""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from diagbase import vecteurs
from diagbase.api import assistant as api_assistant
from diagbase.assistant import combinee
from diagbase.assistant.passages import FiltresPassages, PassagesEnMemoire, RecherchePassagesBase
from diagbase.assistant.redaction import (
    SourceNumerotee,
    TableauNumerote,
    message_utilisateur,
    phrases_citees,
)
from diagbase.assistant.routage import router
from diagbase.assistant.service import (
    COMBINEE_AUCUN_DOCUMENT,
    COMBINEE_SANS_LIEN,
    COMBINEE_TROUVE,
    ReponseAssistant,
    combinee_pas_trouve,
    repondre,
)
from diagbase.config import Settings
from diagbase.models import Role
from tests.questions.jeu_combine import CAS, charger

# --- Routing and words (no database) ------------------------------------------------------


@pytest.mark.parametrize(
    ("question", "route"),
    [
        ("Les DPE classés G à Valbrune : que disent leurs recommandations ?", "combinee"),
        ("Que disent les recommandations des DPE classés G à Valbrune ?", "combinee"),
        ("Combien de DPE classés F ou G à Valbrune et que recommandent-ils ?", "combinee"),
        ("Quels DPE de classe F : que disent-ils sur la ventilation ?", "combinee"),
        ("Les factures de Valbrune : que disent les conditions de paiement ?", "documents"),
        # One criterion and no count asked: a question about the text, as before.
        ("Dans les rapports, où est-il question de termites dans la charpente ?", "documents"),
        ("Que disent les documents sur la sismicité et les argiles ?", "documents"),
        # A report named still wins; figures alone stay SQL.
        ("Que dit le rapport n° 12 sur les DPE classés G à Valbrune ?", "documents"),
        ("Combien de DPE classés G à Valbrune ?", "sql"),
        # Criteria only, nothing left to look for in the text.
        ("Les DPE classés G à Valbrune : que disent-ils ?", "documents"),
    ],
)
def test_routing(question, route):
    r = router(question)
    assert r.route == route, question
    if route == "combinee":
        assert "sélection chiffrée" in r.raison


def test_content_words_drop_the_criteria():
    q = "Les DPE classés G à Valbrune : que disent leurs recommandations ?"
    assert combinee.termes_contenu(q, None) == "recommandations"
    q = "Les diagnostics amiante positifs : que disent les rapports sur le flocage ?"
    assert combinee.termes_contenu(q, None) == "flocage"
    q = "Combien de DPE classés F ou G à Valbrune et que recommandent-ils ?"
    assert combinee.termes_contenu(q, None) == "recommandent"
    # The value really run (dictionary of the base) is a criterion too, even lower case.
    sql = "SELECT * FROM v WHERE ville = 'Lyon' AND classe = 'G'"
    assert combinee.termes_contenu("dpe g a lyon : que disent-ils du toit ?", None, sql) == "toit"


def test_conditions_and_rewritten_filter():
    assert combinee.nb_conditions("SELECT a FROM v WHERE x = 1 AND y IN (1, 2)") == 2
    assert combinee.nb_conditions("SELECT a FROM v") == 0
    assert combinee.nb_conditions("pas du SQL (") == 0
    sql = (
        "SELECT diagnostic_id, ville FROM v_diagnostics_complets WHERE classe = 'G' "
        "ORDER BY date_visite DESC LIMIT 50"
    )
    assert combinee.sql_documents(sql, "sqlite", "diagnostic_id") == (
        "SELECT DISTINCT diagnostic_id, rapport_id FROM v_diagnostics_complets "
        "WHERE classe = 'G' ORDER BY diagnostic_id, rapport_id"
    )
    count = "SELECT COUNT(*) AS nombre FROM v_diagnostics_complets"
    assert combinee.sql_documents(count, "sqlite", None) == (
        "SELECT DISTINCT rapport_id FROM v_diagnostics_complets ORDER BY rapport_id"
    )
    # Not a plain filter: no safe way back to the documents.
    for refus in [
        "SELECT ville, COUNT(*) FROM v GROUP BY ville HAVING COUNT(*) > 2",
        "SELECT a FROM v WHERE a IN (SELECT a FROM v)",
        "WITH t AS (SELECT a FROM v) SELECT a FROM t",
        "SELECT a FROM v UNION SELECT a FROM v",
        "pas du SQL (",
    ]:
        assert combinee.sql_documents(refus, "sqlite", None) is None, refus


def test_diversify_two_passages_per_document():
    class P:
        def __init__(self, rapport_id: int) -> None:
            self.rapport_id = rapport_id

    ps = [P(1), P(1), P(1), P(2), P(3), P(3), P(4)]
    out = combinee.diversifier(ps, 5)
    assert [p.rapport_id for p in out] == [1, 1, 2, 3, 3]


def test_citations_of_table_lines():
    texte = (
        "Deux DPE sont classés G [L1, L2]. Il faut isoler les combles [1]. "
        "La ligne 9 n'existe pas [L9]. Rien à citer."
    )
    phrases, retirees = phrases_citees(texte, nb_sources=1, nb_lignes=2)
    assert [(p.texte, p.citations, p.lignes) for p in phrases] == [
        ("Deux DPE sont classés G.", [], [1, 2]),
        ("Il faut isoler les combles.", [1], []),
    ]
    assert retirees == 2
    # Outside a combined answer, a line citation is no citation.
    assert phrases_citees("Deux DPE [L1].", 1)[0] == []


def test_message_to_the_ai_numbers_the_table_lines():
    tableau = TableauNumerote(["ville", "classe"], [["Valbrune", "G"], ["Valbrune", None]], 30)
    msg = message_utilisateur(
        "Que recommandent-ils ?", [SourceNumerotee(1, "Rapport n° 4, page 2", "Isoler.")], tableau
    )
    assert "Tableau (30 ligne(s), les 2 premières ci-dessous) :" in msg
    assert "L1 : ville = Valbrune ; classe = G" in msg
    assert "L2 : ville = Valbrune ; classe = (vide)" in msg
    assert "Passages :\n\n[1] Rapport n° 4, page 2\nIsoler." in msg


def test_memory_search_restricted_to_several_reports():
    from diagbase.assistant.passages import PassageMemoire

    rech = PassagesEnMemoire(
        [PassageMemoire(1, 10, 1, "isoler les combles"), PassageMemoire(2, 11, 1, "isoler")]
    )
    found = rech(None, "isoler", 5, FiltresPassages(rapport_ids=(11,)))
    assert [p.rapport_id for p in found] == [11]


# --- The whole chain on a real base ------------------------------------------------------


@pytest.fixture
def ids(session: Session) -> dict[str, int]:
    return charger(session)


class FauxRedacteur:
    """Writes from what it receives; records the table it was given."""

    def __init__(self, texte: str) -> None:
        self.texte = texte
        self.tableau: TableauNumerote | None = None
        self.sources: list[SourceNumerotee] = []

    def __call__(
        self, question: str, sources: list[SourceNumerotee], tableau: TableauNumerote | None = None
    ) -> str:
        self.sources, self.tableau = sources, tableau
        return self.texte


def _repondre(
    session: Session, settings: Settings, question: str, redacteur: Any = None, **kw: Any
) -> ReponseAssistant:
    return repondre(
        session,
        session.get_bind(),  # type: ignore[arg-type]
        question,
        utilisateur="lecteur",
        peut_reviser=False,
        settings=settings,
        recherche=RecherchePassagesBase(Role.LECTEUR),
        sections=[],
        redacteur=redacteur,
        **kw,
    )


def _cles(rep: ReponseAssistant, ids: dict[str, int]) -> list[str]:
    par_id = {v: k for k, v in ids.items()}
    return [par_id[s.rapport_id] for s in rep.sources if s.rapport_id is not None]


def test_without_key_table_and_passages_of_the_kept_documents_only(session, settings, ids):
    q = "Les DPE classés G à Valbrune : que disent leurs recommandations ?"
    rep = _repondre(session, settings, q)
    assert (rep.route, rep.mode, rep.trouve) == ("combinee", "extraits", True)
    assert rep.message == COMBINEE_TROUVE
    assert rep.requete is not None and rep.requete.ok and rep.requete.resultat is not None
    assert rep.requete.resultat.nb_lignes == 2  # the table: the two DPE G of Valbrune
    assert rep.nb_documents == 2
    cles = _cles(rep, ids)
    assert set(cles) == {"dpe_g_tilleuls", "dpe_g_erables"}
    for s in rep.sources:
        assert "Recommandations" in s.texte
        assert s.lien == f"/rapports/{s.rapport_id}?page={s.page}&passage={s.passage_id}"
        assert s.zones and s.lignes  # framed on the page, tied to its line of the table
    lignes = sorted(n for s in rep.sources for n in s.lignes)
    assert lignes == [1, 2]


def test_count_question_restricts_the_search_too(session, settings, ids):
    q = "Combien de DPE classés G à Valbrune, et que disent leurs recommandations ?"
    rep = _repondre(session, settings, q)
    assert rep.route == "combinee" and rep.requete is not None and rep.requete.resultat
    assert rep.requete.resultat.colonnes == ["nombre"]
    assert set(_cles(rep, ids)) == {"dpe_g_tilleuls", "dpe_g_erables"}
    assert all(s.lignes == [] for s in rep.sources)  # an aggregate has no line per document


def test_no_document_kept(session, settings, ids):
    rep = _repondre(
        session, settings, "Les DPE classés A à Valbrune : que disent leurs recommandations ?"
    )
    assert (rep.route, rep.trouve, rep.message) == ("combinee", False, COMBINEE_AUCUN_DOCUMENT)
    assert rep.nb_documents == 0 and rep.sources == []
    assert rep.requete is not None and rep.requete.ok  # the empty table is still shown


def test_nothing_in_the_text_of_the_kept_documents(session, settings, ids):
    rep = _repondre(
        session, settings, "Les DPE classés G à Valbrune : que disent-ils sur la piscine ?"
    )
    assert (rep.trouve, rep.message) == (False, combinee_pas_trouve(2))
    assert rep.sources == []
    assert combinee_pas_trouve(1).endswith("du document retenu.")


def test_written_answer_cites_table_lines_and_passages(session, settings, ids):
    faux = FauxRedacteur(
        "Deux DPE de Valbrune sont classés G [L1, L2]. "
        "L'un recommande d'isoler les combles [1]. "
        "Le propriétaire a déjà commandé les travaux."  # invented: removed
    )
    q = "Les DPE classés G à Valbrune : que disent leurs recommandations ?"
    rep = _repondre(session, settings, q, faux)
    assert rep.mode == "redige" and rep.route == "combinee"
    assert [(p.citations, p.lignes) for p in rep.phrases] == [([], [1, 2]), ([1], [])]
    assert rep.phrases_retirees == 1
    assert faux.tableau is not None and faux.tableau.total == 2
    assert "ville" in faux.tableau.colonnes
    assert all("du tableau)" in s.titre for s in faux.sources)  # passages tied to their lines


def test_ai_without_answer_or_down_keeps_table_and_passages(session, settings, ids):
    q = "Les DPE classés G à Valbrune : que disent leurs recommandations ?"
    rep = _repondre(session, settings, q, FauxRedacteur("AUCUNE_REPONSE"))
    assert rep.mode == "extraits" and rep.sources

    def panne(*_: Any, **__: Any) -> str:
        raise TimeoutError

    rep = _repondre(session, settings, q, panne)
    assert rep.mode == "extraits" and rep.sources and rep.requete is not None


def test_refused_query_and_forced_route(session, settings, ids, monkeypatch):
    # Forced by the user on a question the guard cannot answer: the refusal is shown.
    from diagbase.nlsql.service import Reponse

    def refus(*_: Any, **__: Any) -> Reponse:
        return Reponse(ok=False, sql=None, reformulation=None, source="mock", motif="Refusé.")

    monkeypatch.setattr("diagbase.assistant.service.ask", refus)
    rep = _repondre(session, settings, "les recommandations", route="combinee")
    assert (rep.route, rep.trouve, rep.message) == ("combinee", False, "Refusé.")


def test_table_that_cannot_be_traced_back(session, settings, ids, monkeypatch):
    monkeypatch.setattr(combinee, "sql_documents", lambda *_: None)
    q = "Les DPE classés G à Valbrune : que disent leurs recommandations ?"
    rep = _repondre(session, settings, q)
    assert (rep.trouve, rep.message) == (False, COMBINEE_SANS_LIEN)
    assert rep.requete is not None and rep.requete.ok


def test_evaluation_set_words_alone(session, settings, ids):
    """Every combined question of the set: never a passage outside the SQL selection, the
    expected documents found, and the questions without answer say so."""
    for cas in CAS:
        rep = _repondre(session, settings, cas.question)
        assert rep.route == "combinee", cas.question
        cles = _cles(rep, ids)
        assert not set(cles) & set(cas.interdits), cas.question
        if cas.vide == "aucun_document":
            assert rep.message == COMBINEE_AUCUN_DOCUMENT, cas.question
        elif cas.vide == "pas_trouve":
            assert not rep.trouve and rep.message.startswith("Je ne trouve pas"), cas.question
        elif not cas.reformulation:
            assert set(cas.attendus) <= set(cles), cas.question
            if cas.premier:
                assert cles[0] == cas.premier, cas.question


def test_hybrid_search_with_the_fake_model(session, settings, monkeypatch):
    monkeypatch.setenv("DIAGBASE_EMBEDDINGS_MODEL", "mock")
    vecteurs._CACHE.clear()
    try:
        ids = charger(session)  # vectorised like at deposit time
        q = "Les DPE classés G à Valbrune : que disent leurs recommandations ?"
        rep = _repondre(session, settings, q)
        assert set(_cles(rep, ids)) == {"dpe_g_tilleuls", "dpe_g_erables"}
        # Meaning never answers alone, even restricted to the kept documents.
        rep = _repondre(
            session, settings, "Les DPE classés G à Valbrune : que disent-ils sur la piscine ?"
        )
        assert rep.sources == [] and not rep.trouve
    finally:
        vecteurs._CACHE.clear()


# --- API -------------------------------------------------------------------------------------


@pytest.fixture
def api(engine, ids) -> Iterator[tuple[TestClient, dict[str, int]]]:
    app = FastAPI()
    app.include_router(api_assistant.router)
    faux = FauxRedacteur("Deux DPE sont classés G [L1, L2]. Il faut isoler les combles [1].")
    app.dependency_overrides[api_assistant.get_redacteur] = lambda: faux
    with TestClient(app) as c:
        yield c, ids


def test_api_combined_answer(api):
    client, _ = api
    r = client.post(
        "/api/assistant",
        json={"question": "Les DPE classés G à Valbrune : que disent leurs recommandations ?"},
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["route"] == "combinee" and body["mode"] == "redige"
    assert body["nb_documents"] == 2
    assert body["requete"]["nb_lignes"] == 2 and body["requete"]["sql"].startswith("SELECT")
    assert body["phrases"] == [
        {"texte": "Deux DPE sont classés G.", "citations": [], "lignes": [1, 2]},
        {"texte": "Il faut isoler les combles.", "citations": [1], "lignes": []},
    ]
    src = body["sources"][0]
    assert src["zones"][0] == {
        "page": src["page"],
        "x0": 50.0,
        "top": 100.0,
        "x1": 300.0,
        "bottom": 120.0,
        "largeur_page": 595.0,
        "hauteur_page": 842.0,
    }
    assert src["lignes"] and src["fichier"].endswith(".pdf")


def test_api_forced_combined_route(api):
    client, _ = api
    r = client.post(
        "/api/assistant",
        json={"question": "Les DPE classés G à Valbrune : recommandations", "route": "combinee"},
    )
    assert r.status_code == 200 and r.json()["route"] == "combinee"


# --- Measure (words alone / hybrid, citations) ----------------------------------------------


def test_measure_words_alone_and_citations(session, settings, ids):
    from tests.questions.mesure_combinee import RedacteurDeterministe, mesurer

    m = mesurer(session, settings, ids, RedacteurDeterministe())
    assert m.questions == len(CAS)
    assert m.hors_selection == 0  # never a passage outside the SQL selection
    assert m.sans_reponse_dites == m.sans_reponse == 2
    assert m.rang1 == m.rang1_attendus
    assert m.trouves >= m.attendus - 4  # reformulations may miss with the words alone
    # The invented sentence is removed each time; every kept sentence cites a real source.
    assert m.phrases_retirees >= 1 and m.citations_invalides == 0 and m.phrases_gardees


def test_measure_script_runs_without_network(monkeypatch, capsys):
    from tests.questions import mesure_combinee

    monkeypatch.setenv("DIAGBASE_EMBEDDINGS_MODEL", "mock")
    monkeypatch.setenv("DIAGBASE_AI_PROVIDER", "mock")
    # The script sets these itself: registered here so they are restored after the test.
    monkeypatch.setenv("DIAGBASE_DATABASE_URL", "sqlite://")
    monkeypatch.setenv("DIAGBASE_READONLY_DATABASE_URL", "")
    vecteurs._CACHE.clear()
    try:
        assert mesure_combinee.main() == 0
    finally:
        vecteurs._CACHE.clear()
        from diagbase.config import get_settings

        get_settings.cache_clear()
    out = capsys.readouterr().out
    assert "Mots seuls" in out and "Hybride (mots + sens)" in out and "hors sélection 0" in out
