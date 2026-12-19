from __future__ import annotations

from diagbase.benchmark import _liasses_markdown, compare, run, to_markdown
from diagbase.benchmark_domaine import Score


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


def test_benchmark_mesure_les_liasses_a_part(tmp_path, monkeypatch):
    """Issue #117: bundles are measured in their own base; the regular figures do not move."""
    from diagbase import db

    monkeypatch.setattr(db, "_engine", None)
    seul = run(tmp_path / "seul", n=6, seed=3)
    monkeypatch.setattr(db, "_engine", None)
    res = run(tmp_path / "avec", n=6, seed=3, liasses=3)
    assert not seul.liasses
    assert res.liasses["n"] == 3 and res.liasses["exactes"] == 3
    assert res.liasses["diagnostics"].pct == 100
    assert res.liasses["champs"].total > 0 and res.liasses["champs"].pct == 100
    assert sum(res.liasses["statuts"].values()) == res.liasses["diagnostics"].total
    # The 6 regular reports give exactly the same figures with or without bundles.
    assert res.pipeline["statuts"] == seul.pipeline["statuts"]
    assert {k: (v.ok, v.total) for k, v in res.par_source.items()} == {
        k: (v.ok, v.total) for k, v in seul.par_source.items()
    }
    assert res.revue["interventions"] == seul.revue["interventions"]
    md = to_markdown(res)
    assert "--liasses 3" in md
    assert "| Liasses découpées exactement (type + pages) | 3/3 |" in md
    assert "## 7. Liasses" in md and "mal découpées" not in md
    md_seul = to_markdown(seul)
    assert "Liasses" not in md_seul and "--liasses" not in md_seul


def test_liasse_mal_decoupee_compte_ses_champs_faux(tmp_path, monkeypatch):
    import json

    from diagbase import db
    from diagbase.benchmark import measure_liasses
    from diagbase.domaines.immobilier.demo.generator import generate

    monkeypatch.setattr(db, "_engine", None)
    demo = tmp_path / "demo"
    generate(demo, n=2, seed=4, n_liasses=2)
    manifest = demo / "verite_liasses.json"
    verite = json.loads(manifest.read_text(encoding="utf-8"))
    # Pretend the truth says otherwise for the first bundle: one diagnostic shifted by a page.
    verite[0]["diagnostics"][0]["page_fin"] += 1
    manifest.write_text(json.dumps(verite), encoding="utf-8")
    res = measure_liasses(tmp_path, demo)
    assert res["exactes"] == 1
    assert res["diagnostics"].total - res["diagnostics"].ok == 1
    assert res["champs"].pct < 100
    assert len(res["erreurs"]) == 1 and res["erreurs"][0].startswith(verite[0]["fichier"])
    md = "\n".join(_liasses_markdown(res))
    assert "Liasses mal découpées" in md and verite[0]["fichier"] in md


def test_payload_tolere_une_sortie_vide_ou_illisible():
    from diagbase.benchmark import _payload

    assert _payload(None) == {}
    assert _payload("pas du JSON") == {}
    assert _payload('{"a": 1}') == {"a": 1}


def test_scans_abimes_section_a_part(tmp_path, monkeypatch):
    """Issue #123: damaged scans measured apart, by kind, with wrong and reviewed verdicts."""
    from diagbase import benchmark
    from diagbase.extraction import mesure_lecture
    from diagbase.extraction.mesure_lecture import DEGRADATIONS, ReadingResult

    calls = []

    def fake(pdf_dir, verite, work, seed, max_scans):
        calls.append((seed, max_scans))
        out = {}
        for i, kind in enumerate(DEGRADATIONS):
            r = ReadingResult("tesseract", documents=2, champs=10, champs_exacts=9 - i)
            r.verdicts_en_revue = i
            out[kind] = r
        out["rotation"].verdicts_faux = ["inversé : rapport_0001.pdf resultat.x"]
        return out

    monkeypatch.setattr(mesure_lecture, "measure_damaged_scans", fake)
    abimes = benchmark.measure_scans_abimes(tmp_path, tmp_path, [], 42, 6)
    assert calls == [(42, 6)]
    assert abimes["n"] == 6
    assert abimes["par_jeu"]["bruit"]["champs"] == Score(ok=8, total=10)
    md = "\n".join(benchmark._abimes_markdown(abimes))
    assert "## 8. Scans abîmés" in md
    assert "| rotation | 2 | 9/10 (90.0 %) | 1 | 0 |" in md
    assert "| basse résolution | 2 | 7/10 (70.0 %) | 0 | 2 |" in md
    assert "- rotation — inversé : rapport_0001.pdf resultat.x" in md
    assert benchmark._abimes_summary(abimes) == ["| Verdicts faux (scans abîmés) | 1 |"]
    assert benchmark._abimes_markdown({}) == [] and benchmark._abimes_summary({}) == []
