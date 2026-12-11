"""Routing rules and text helpers of the assistant (no AI, no database)."""

from __future__ import annotations

import pytest

from diagbase.assistant.passages import (
    FiltresPassages,
    PassagesEnMemoire,
    marques_vers_positions,
)
from diagbase.assistant.routage import router, sans_reference
from diagbase.assistant.service import termes_recherche
from diagbase.assistant.texte import extrait, racines, stem
from tests.questions.jeu_assistant import PASSAGES


@pytest.mark.parametrize(
    ("question", "route", "rapport"),
    [
        ("Que dit le rapport n° 12 sur les combles ?", "documents", 12),
        ("rapport No 4 : chaudière ?", "documents", 4),
        ("Combien de rapports n° 5 ?", "documents", 5),  # a report reference wins
        ("Selon les rapports, y a-t-il de l'amiante ?", "documents", None),
        ("Comment exporter ?", "aide", None),
        ("Où régler le seuil ?", "aide", None),
        ("mot de passe oublié", "aide", None),
        ("Quels filtres pour les DPE G ?", "sql", None),  # tool word, but a list is asked
        ("Combien de DPE G ?", "sql", None),
        ("DPE classe G à Valbrune", "sql", None),  # only criteria recognised by the translator
        ("chaudière à condensation", "documents", None),  # fallback
    ],
)
def test_rules(question, route, rapport):
    r = router(question)
    assert (r.route, r.rapport_id) == (route, rapport)
    assert r.raison


def test_search_terms_drop_reference_and_meta_words():
    assert "12" not in sans_reference("rapport n° 12 sur les combles")
    assert termes_recherche("Que dit le rapport n° 12 sur les combles ?") == "combles"
    assert termes_recherche("Que disent les documents ?") == ""


def test_light_stem():
    assert stem("isolation") == stem("isoles") == "isol"
    assert stem("gaz") == "gaz"
    assert racines("Combles isolés") == racines("isolation des combles")


def test_excerpt_offsets_point_at_searched_words():
    texte = "mot " * 120 + "Les combles sont isolés. " + "fin " * 120
    court, spans = extrait(texte, racines("combles"))
    assert court.startswith("… ") and court.endswith(" …") and len(court) < 340
    assert [court[d:f] for d, f in spans] == ["combles"]
    court, spans = extrait("Combles isolés.", racines("isolation"))
    assert [court[d:f] for d, f in spans] == ["isolés"]


def test_in_memory_search():
    recherche = PassagesEnMemoire(PASSAGES)
    found = recherche(None, "isolation", 3, FiltresPassages())
    assert {(p.rapport_id, p.page) for p in found} == {(12, 3), (12, 4)}
    only = recherche(None, "isolation", 3, FiltresPassages(rapport_id=99))
    assert only == []
    assert recherche(None, "de la", 3, FiltresPassages()) == []


def test_marks_become_offsets():
    texte, spans = marques_vers_positions(
        "Les <mark>combles</mark> &amp; <mark>l&#x27;isolation</mark> …"
    )
    assert texte == "Les combles & l'isolation …"
    assert [texte[d:f] for d, f in spans] == ["combles", "l'isolation"]
    assert marques_vers_positions("") == ("", [])
