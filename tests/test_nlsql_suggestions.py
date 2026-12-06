"""Live suggestions while typing (issue #42)."""

from __future__ import annotations

import time

from diagbase.nlsql.suggestions import normaliser, suggerer

DICO = {
    "valeurs": {
        "ville": ["Valbrune", "Saint-Éloi", "Vernay"],
        "classe": ["A", "B", "F"],
        "type_diagnostic": ["DPE", "Électricité", "Amiante"],
    },
    "alias": {"ville": {"val": "Valbrune", "stelo": "Saint-Éloi"}},
}


def _textes(debut, **kw):
    return [s["texte"] for s in suggerer(None, debut, dictionnaire=DICO, **kw)]


def test_normaliser():
    assert normaliser("  ÉlecTricité  ") == "electricite"


def test_valeurs_sans_accent_ni_casse():
    assert "Électricité" in _textes("ELECTRIC")
    assert "Saint-Éloi" in _textes("eloi")  # word inside a value


def test_remplace_le_dernier_mot():
    s = [x for x in suggerer(None, "DPE à valb", dictionnaire=DICO) if x["type"] == "valeur"]
    assert s[0]["texte"] == "Valbrune" and s[0]["remplacement"] == "DPE à Valbrune"
    assert s[0]["colonne"] == "ville"


def test_alias_valides():
    s = suggerer(None, "stel", dictionnaire=DICO)
    assert any(x["type"] == "alias" and x["remplacement"] == "Saint-Éloi" for x in s)


def test_questions_types_et_ville():
    assert any("expirent" in t for t in _textes("quels diagnostics exp"))
    assert "Quels DPE à Valbrune ?" in _textes("dpe valb")


def test_trop_court_ou_vide_et_limite():
    assert suggerer(None, "", dictionnaire=DICO) == []
    assert suggerer(None, "v", dictionnaire=DICO) == []
    assert len(suggerer(None, "qu", dictionnaire=DICO, limite=3)) <= 3
    assert suggerer(None, "valb", dictionnaire=DICO, limite=0) == []


def test_sans_correspondance():
    assert suggerer(None, "zzzzz", dictionnaire=DICO) == []


def test_temps_de_reponse():
    gros = {"valeurs": {"ville": [f"Ville{i:04d}" for i in range(100)] * 8}, "alias": {}}
    debut = time.perf_counter()
    for _ in range(50):
        suggerer(None, "quels dpe à vil", dictionnaire=gros)
    moyenne = (time.perf_counter() - debut) / 50
    assert moyenne < 0.05  # 50 ms per keystroke is generous; typical is ~1 ms


def test_depuis_la_base(session):  # builds the dictionary itself
    assert isinstance(suggerer(session, "dp"), list)
