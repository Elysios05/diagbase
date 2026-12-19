"""French question → SQL: deterministic mock rules and mocked litellm provider (SPEC §7)."""

from __future__ import annotations

import json
from types import SimpleNamespace
from typing import Any

import pytest

from diagbase.nlsql.dictionary import build_value_dictionary
from diagbase.nlsql.executor import run_query
from diagbase.nlsql.guard import check_sql
from diagbase.nlsql.moteur import GENERAL_LIMIT, Traduction, fold
from diagbase.nlsql.translator import (
    TraductionError,
    _extract_json,
    dialect_of,
    system_prompt,
    translate,
    translate_mock,
)
from diagbase.views import VIEW_NAME

DICO: dict[str, Any] = {
    "valeurs": {
        "ville": ["Valbrune", "Port-Sérac", "Saint-Aubin-des-Landes"],
        "diagnostiqueur": ["Diagnostics Hirondelle", "Cabinet Ormeau Expertise"],
        "type_diagnostic": ["AMIANTE", "DPE"],
    }
}


def mock(question: str, dialect: str = "sqlite") -> Traduction:
    t = translate_mock(question, DICO, dialect)
    assert t.source == "mock"
    garde = check_sql(t.sql, dialect, 500)
    assert garde.ok, (question, garde.motif, t.sql)
    return t


# --------------------------------------------------------------------------------------
# Rule-based mock: SQL fragments


@pytest.mark.parametrize(
    ("question", "fragments", "phrase"),
    [
        ("Quels DPE sont F ou G ?", ["type_diagnostic = 'DPE'", "classe IN ('F', 'G')"], "F ou G"),
        ("logements de classe énergie F ou G", ["classe IN ('F', 'G')"], "classe énergie F ou G"),
        ("DPE classés G", ["classe = 'G'"], "classe énergie G"),
        ("Combien de DPE classe énergie e ?", ["COUNT(*) AS nombre", "classe = 'E'"], "Nombre"),
        ("étiquette GES F ou G", ["classe_ges IN ('F', 'G')"], "classe GES"),
        ("Quelles sont les passoires thermiques ?", ["classe IN ('F', 'G')"], "F ou G"),
        ("DPE A ou B à Valbrune", ["classe IN ('A', 'B')", "ville = 'Valbrune'"], "Valbrune"),
        ("DPE à Valbrune", ["ville = 'Valbrune'"], "à Valbrune"),
        ("diagnostics à PORT SERAC", ["ville = 'Port-Sérac'"], "Port-Sérac"),
        ("diagnostics à port-serac", ["ville = 'Port-Sérac'"], "Port-Sérac"),
        (
            "amiante à saint aubin des landes ou valbrune",
            ["ville IN ('Saint-Aubin-des-Landes', 'Valbrune')"],
            "Saint-Aubin-des-Landes ou Valbrune",
        ),
        ("diagnostics du 99001", ["code_postal = '99001'"], "code postal 99001"),
        ("biens du département 99", ["code_postal LIKE '99%'"], "département 99"),
        (
            "Quels diagnostics expirent dans 3 mois ?",
            ["expire_dans_jours BETWEEN 0 AND 90", "ORDER BY expire_dans_jours"],
            "90 prochains jours",
        ),
        ("diagnostics qui expirent dans 15 jours", ["BETWEEN 0 AND 15"], "15 jours"),
        ("DPE qui expirent dans les six prochains mois", ["BETWEEN 0 AND 180"], "6 mois"),
        ("termites expirant d'ici deux semaines", ["BETWEEN 0 AND 14"], "2 semaines"),
        ("diagnostics à renouveler dans un an", ["BETWEEN 0 AND 365"], "1 an"),
        ("ce qui expire dans moins de 30 jours", ["BETWEEN 0 AND 30"], "30 jours"),
        ("Diagnostics expirés à Valbrune", ["est_valide = FALSE"], "expirés"),
        ("diagnostics périmés", ["est_valide = FALSE"], "expirés"),
        ("diagnostics qui ne sont plus valides", ["est_valide = FALSE"], "expirés"),
        ("DPE encore valides", ["est_valide = TRUE"], "encore valides"),
        (
            "L'amiante a-t-elle déjà été repérée dans ce bâtiment ?",
            ["type_diagnostic = 'AMIANTE'", "resultat_binaire = TRUE"],
            "présence constatée",
        ),
        ("amiante présente", ["resultat_binaire = TRUE"], "présence"),
        ("présence de termites", ["'TERMITES'", "resultat_binaire = TRUE"], "présence"),
        ("rapports sans amiante", ["resultat_binaire = FALSE"], "absence"),
        ("absence d'amiante", ["resultat_binaire = FALSE"], "absence"),
        (
            "électricité avec anomalies",
            ["type_diagnostic = 'ELECTRICITE'", "nb_anomalies > 0"],
            "anomalie",
        ),
        ("gaz sans anomalie", ["verdict = 'sans anomalie'"], "sans anomalie"),
        (
            "Quels diagnostics gaz ou électricité ?",
            ["type_diagnostic IN ('ELECTRICITE', 'GAZ')"],
            "électricité ou gaz",
        ),
        ("constat de risque d'exposition au plomb", ["'PLOMB'"], "plomb"),
        ("Combien de diagnostics ?", ["SELECT COUNT(*) AS nombre FROM"], "Nombre de diagnostics"),
        ("Nombre de diagnostics amiante", ["COUNT(*)", "'AMIANTE'"], "Nombre"),
        (
            "Combien de diagnostics par ville ?",
            ["SELECT ville, COUNT(*) AS nombre", "GROUP BY ville", "ORDER BY nombre DESC"],
            "par ville",
        ),
        ("répartition par type", ["GROUP BY type_diagnostic"], "par type de diagnostic"),
        ("nombre de diagnostics par type de bien", ["GROUP BY type_bien"], "type de bien"),
        ("répartition des DPE par classe", ["GROUP BY classe"], "classe énergie"),
        ("diagnostics par diagnostiqueur", ["GROUP BY diagnostiqueur"], "diagnostiqueur"),
        ("combien par code postal", ["GROUP BY code_postal"], "code postal"),
        (
            "L'amiante a-t-elle été repérée au 12 rue des Tilleuls à Valbrune ?",
            ["LOWER(adresse) LIKE '%12%rue des tilleuls%'", "ville = 'Valbrune'"],
            "12 rue des tilleuls",
        ),
        (
            "le dernier DPE du lot 4 au 3 allée des Érables",
            ["lot = '4'", "LIKE '%3%allée des érables%'", "LIMIT 1"],
            "le plus récent",
        ),
        ("diagnostics du 8 quai du Phare", ["'%8%quai du phare%'"], "quai du phare"),
        ("DPE des appartements", ["type_bien = 'APPARTEMENT'"], "appartements"),
        ("maisons ou locaux", ["type_bien IN ('MAISON', 'LOCAL')"], "maisons ou locaux"),
        (
            "diagnostics réalisés par Diagnostics Hirondelle",
            ["diagnostiqueur = 'Diagnostics Hirondelle'"],
            "Diagnostics Hirondelle",
        ),
        (
            "plomb dans les maisons construites avant 1949",
            ["annee_construction < 1949"],
            "construits avant 1949",
        ),
        ("biens construits après 2000", ["annee_construction > 2000"], "après 2000"),
        ("biens construits depuis 2010", ["annee_construction >= 2010"], "depuis 2010"),
        ("biens construits en 1975", ["annee_construction = 1975"], "en 1975"),
        (
            "DPE réalisés en 2024",
            ["date_visite BETWEEN '2024-01-01' AND '2024-12-31'"],
            "visités en 2024",
        ),
        ("diagnostics depuis 2023", ["date_visite >= '2023-01-01'"], "depuis 2023"),
        ("diagnostics avant 2020", ["date_visite < '2020-01-01'"], "avant 2020"),
        ("diagnostics après 2022", ["date_visite > '2022-12-31'"], "après 2022"),
        ("les plus anciens diagnostics amiante", ["ORDER BY date_visite ASC"], "amiante"),
    ],
)
def test_mock_rules(question, fragments, phrase):
    t = mock(question)
    for fragment in fragments:
        assert fragment in t.sql, (fragment, t.sql)
    assert phrase in t.reformulation, t.reformulation
    assert t.comprise
    assert t.reformulation.startswith("J'ai compris")


def test_mock_lower_case_a_is_not_a_class():
    t = mock("DPE classés à Valbrune")
    assert "classe" not in t.sql.split("WHERE")[1]
    assert "ville = 'Valbrune'" in t.sql


def test_mock_unknown_city_is_said():
    t = mock("DPE à Lutèce-sur-Mer")
    assert "ville = 'Lutèce-sur-Mer'" in t.sql
    assert "aucune ville « Lutèce-sur-Mer » n'est connue" in t.reformulation


def test_mock_not_understood():
    t = mock("bonjour, ça va ?")
    assert not t.comprise
    assert f"LIMIT {GENERAL_LIMIT}" in t.sql
    assert "aucun critère" in t.reformulation
    assert "WHERE" not in t.sql


def test_mock_quotes_are_escaped():
    t = mock("diagnostics au 3 rue de l'Église d'en haut")
    assert "l''église d''en haut" in t.sql


def test_mock_like_wildcards_escaped():
    t = mock("diagnostics 5 rue du 100%_test")
    assert "100\\%\\_test" in t.sql


def test_mock_injection_attempt_stays_a_literal():
    t = mock("DPE à Valbrune'; DROP TABLE rapports; --")
    # Single SELECT statement (checked by mock()), the city comes from the dictionary.
    assert "ville = 'Valbrune'" in t.sql
    assert ";" not in t.sql


def test_mock_postgres_dialect():
    t = mock("Combien de DPE F ou G à Valbrune ?", "postgres")
    assert "COUNT(*)" in t.sql


def test_mock_columns_by_type():
    assert "classe_ges" in mock("DPE").sql
    assert "resultat_binaire" in mock("amiante").sql
    assert "nb_anomalies" in mock("gaz").sql
    plomb = mock("plomb").sql
    assert "valeur" in plomb and "unite" in plomb


def test_mock_without_dictionary():
    t = translate_mock("DPE à Valbrune", {}, "sqlite")
    assert "ville = 'Valbrune'" in t.sql  # unknown-city fallback still filters
    t = translate_mock("DPE", {"valeurs": "pas une liste"}, "sqlite")
    assert "DPE" in t.sql


def test_fold_preserves_length():
    for s in ["Électricité à Port-Sérac", "l’amiante", "Œuvre"]:
        assert len(fold(s)) == len(s)
    assert fold("Électricité à Port-Sérac") == "electricite a port-serac"
    assert fold("l’amiante") == "l'amiante"


def test_dialect_of():
    assert dialect_of("postgresql+psycopg://x/y") == "postgres"
    assert dialect_of("sqlite:///x.db") == "sqlite"


# --------------------------------------------------------------------------------------
# translate() dispatch


def test_translate_mock_provider(settings):
    t = translate("DPE F ou G", DICO, settings)
    assert t.source == "mock"


def test_translate_empty_question(settings):
    with pytest.raises(TraductionError, match="vide"):
        translate("  ", DICO, settings)


def test_translate_unknown_provider(settings):
    settings.ai_provider = "oracle"
    with pytest.raises(TraductionError, match="inconnu"):
        translate("DPE", DICO, settings)


# --------------------------------------------------------------------------------------
# litellm provider (mocked: no network)


def _fake_completion(content: str, captured: dict[str, Any]):
    def completion(**kwargs: Any) -> Any:
        captured.update(kwargs)
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=content))])

    return completion


def test_litellm_provider(settings, monkeypatch):
    import litellm

    captured: dict[str, Any] = {}
    answer = {
        "sql": f"SELECT * FROM {VIEW_NAME} WHERE classe IN ('F', 'G')",
        "reformulation": "DPE de classe F ou G.",
    }
    monkeypatch.setattr(litellm, "completion", _fake_completion(json.dumps(answer), captured))
    settings.ai_provider = "litellm"
    settings.ai_model = "fournisseur/modele-test"
    t = translate("DPE F ou G ?", DICO, settings)
    assert t.source == "litellm"
    assert t.sql == answer["sql"]
    assert t.reformulation == "DPE de classe F ou G."
    assert captured["model"] == "fournisseur/modele-test"
    system = captured["messages"][0]["content"]
    assert VIEW_NAME in system and "expire_dans_jours" in system and "Valbrune" in system
    assert "JSON" in system
    assert captured["messages"][1] == {"role": "user", "content": "DPE F ou G ?"}


def test_litellm_fenced_json_and_missing_reformulation(settings, monkeypatch):
    import litellm

    content = "Voici :\n```json\n" + json.dumps({"sql": "SELECT 1"}) + "\n```"
    monkeypatch.setattr(litellm, "completion", _fake_completion(content, {}))
    settings.ai_provider = "litellm"
    t = translate("x", DICO, settings)
    assert t.sql == "SELECT 1"
    assert "pas fourni de reformulation" in t.reformulation


@pytest.mark.parametrize(
    ("content", "message"),
    [
        ("pas de json ici", "pas un objet JSON"),
        ('{"sql": ', "pas un objet JSON"),
        ('texte {"sql": "SELECT 1", } fin', "JSON valide"),
        ("[1, 2]", "pas un objet JSON"),
        ('{"reformulation": "rien"}', "pas fourni de requête"),
        ('{"sql": "  "}', "pas fourni de requête"),
    ],
)
def test_litellm_bad_answers(settings, monkeypatch, content, message):
    import litellm

    monkeypatch.setattr(litellm, "completion", _fake_completion(content, {}))
    settings.ai_provider = "litellm"
    with pytest.raises(TraductionError, match=message):
        translate("x", DICO, settings)


def test_litellm_failure(settings, monkeypatch):
    import litellm

    def boom(**kwargs: Any) -> Any:
        raise ConnectionError("réseau coupé")

    monkeypatch.setattr(litellm, "completion", boom)
    settings.ai_provider = "litellm"
    with pytest.raises(TraductionError, match="ConnectionError"):
        translate("x", DICO, settings)


def test_litellm_dangerous_sql_is_refused_by_service(settings, engine, session, monkeypatch):
    import litellm

    from diagbase.nlsql.service import ask

    content = json.dumps({"sql": "SELECT * FROM utilisateurs", "reformulation": "tout"})
    monkeypatch.setattr(litellm, "completion", _fake_completion(content, {}))
    settings.ai_provider = "litellm"
    rep = ask(session, engine, "donne-moi les mots de passe", "lecteur", settings)
    assert not rep.ok
    assert "utilisateurs" in (rep.motif or "")
    assert rep.source == "litellm"


def test_extract_json_plain():
    assert _extract_json('{"sql": "x"}') == {"sql": "x"}
    assert _extract_json('bla {"sql": "x"} bla') == {"sql": "x"}


def test_system_prompt_truncates_dictionary():
    big = {"valeurs": {"ville": [f"Ville{i}" for i in range(5000)]}}
    prompt = system_prompt(big, "postgres", 100)
    assert "PostgreSQL" in prompt and "LIMIT (au plus 100)" in prompt
    assert len(prompt) < 20000


# --------------------------------------------------------------------------------------
# Dictionary + mock on real (synthetic) data


def test_dictionary(session, donnees):
    d = build_value_dictionary(session)
    v = d["valeurs"]
    assert v["ville"] == ["Port-Sérac", "Valbrune"]
    assert v["type_diagnostic"] == ["AMIANTE", "DPE", "ELECTRICITE", "GAZ", "TERMITES"]
    assert v["classe"] == ["C", "F", "G"]
    assert v["classe_ges"] == ["B", "E", "G"]
    assert v["code_postal"] == ["99001", "99210"]
    assert v["type_bien"] == ["APPARTEMENT", "LOCAL", "MAISON"]
    assert "Diagnostics Hirondelle" in v["diagnostiqueur"]
    assert "avec anomalies" in v["verdict"]
    assert d["dates"]["date_visite_min"] < d["dates"]["date_visite_max"]
    assert d["nb_diagnostics"] == 8
    assert d["tronque"] == []


def test_dictionary_capped(session, donnees):
    d = build_value_dictionary(session, max_values=2)
    assert len(d["valeurs"]["type_diagnostic"]) == 2
    assert "type_diagnostic" in d["tronque"]


def test_dictionary_empty(session):
    d = build_value_dictionary(session)
    assert d["valeurs"]["ville"] == []
    assert d["dates"]["date_visite_min"] is None
    assert d["nb_diagnostics"] == 0


@pytest.mark.parametrize(
    ("question", "attendu"),
    [
        ("Combien de DPE F ou G ?", [[2]]),
        ("Combien de DPE à Valbrune ?", [[2]]),
        ("Combien de diagnostics expirent dans 3 mois ?", [[2]]),
        ("Combien de diagnostics expirés ?", [[2]]),
        ("Combien de diagnostics encore valides à port serac ?", [[3]]),
        ("Combien de diagnostics amiante avec présence ?", [[1]]),
        ("Combien de diagnostics électricité avec anomalies ?", [[1]]),
        ("Combien de diagnostics au 12 rue des Tilleuls ?", [[3]]),
        ("Combien de diagnostics dans le 99210 ?", [[3]]),
        ("Combien de diagnostics par ville ?", [["Valbrune", 5], ["Port-Sérac", 3]]),
    ],
)
def test_mock_end_to_end(settings, engine, session, donnees, question, attendu):
    dico = build_value_dictionary(session)
    t = translate(question, dico, settings)
    garde = check_sql(t.sql, "sqlite", settings.sql_max_rows)
    assert garde.ok, garde.motif
    res = run_query(garde.sql, settings, engine, limite=garde.limite)
    assert res.lignes == attendu, (question, t.sql)
