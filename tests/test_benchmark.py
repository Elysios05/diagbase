from __future__ import annotations

from diagbase.benchmark import Score, compare, run, to_markdown


def test_compare_apparie_les_listes_par_code():
    exp = {
        "resultat": {
            "points_controle": [
                {"code": "E01", "resultat": "CONFORME"},
                {"code": "E02", "resultat": "ANOMALIE"},
            ]
        },
        "surface": {"valeur": 12.5, "unite": "m²"},
    }
    got = {
        "resultat": {"points_controle": [{"code": "E02", "resultat": "ANOMALIE"}]},
        "surface": {"valeur": 12.5, "unite": "m2"},
    }
    res = dict(compare(exp, got))
    assert res["resultat.points_controle[].resultat"] is True  # last pairing (E02) matched
    assert res["resultat.points_controle.nombre"] is False
    assert res["surface"] is True
    s = Score()
    s.add(True)
    s.add(False)
    assert s.pct == 50


def test_benchmark_bout_en_bout(tmp_path, monkeypatch):
    from diagbase import db

    monkeypatch.setattr(db, "_engine", None)
    res = run(tmp_path / "bench", n=10, seed=3, reel=True)
    md = to_markdown(res)
    assert res.sorties_valides == 10
    assert sum(res.pipeline["statuts"].values()) == 10
    assert (
        res.revue["economisees"]
        == res.revue["en_revue_sans_apprentissage"] - res.revue["interventions"]
    )
    assert "# Résultats du benchmark" in md and "Interventions économisées" in md
    assert "mode réel non exécuté" in md or "Modèle" in md
    # Localisation of the values (issue #103): text PDFs only here (no scan in this set).
    texte = res.localisation["texte"]
    assert texte.total > 0 and texte.pct >= 95
    assert "Valeurs localisées dans la page (PDF texte)" in md
    assert res.localisation_par_champ["bien.code_postal"].pct == 100
    assert "| `bien.code_postal` | 100.0 % |" in md


def test_benchmark_compte_les_word_separement(tmp_path, monkeypatch):
    from diagbase import db

    monkeypatch.setattr(db, "_engine", None)
    res = run(tmp_path / "bench", n=20, seed=5, docx_ratio=0.25)
    assert res.nb_par_source["Word"] == 5
    assert sum(res.nb_par_source.values()) == 20
    assert res.par_source["Word"].total > 0
    assert sum(res.pipeline["verses_par_source"].values()) == res.pipeline["statuts"].get(
        "COMMITTED", 0
    )
    md = to_markdown(res)
    assert "Champs exacts (Word)" in md and "| Word | 5 |" in md
    assert "Word" not in res.localisation  # no page to frame in a Word document


def test_compare_apparie_les_risques_erp_par_code():
    exp = {
        "resultat": {
            "risques": [
                {"code": "INONDATION", "libelle": "Inondation", "exposition": "OUI"},
                {"code": "SEISME", "libelle": "Séisme", "exposition": "NON"},
            ]
        }
    }
    got = {"resultat": {"risques": list(reversed(exp["resultat"]["risques"]))}}
    res = compare(exp, got)
    assert all(ok for _, ok in res)
    assert ("resultat.risques[].code", True) in res
