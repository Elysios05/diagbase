"""Synthetic roadworthiness test demo: reproducible, 30 documents by default, two layouts, Word
and scans, fictitious centres with deliberate name variants (docs/domaines.md §3.2)."""

from __future__ import annotations

import csv
import inspect
from datetime import date
from pathlib import Path
from typing import Any

from diagbase.domaines.controle_technique.demo.generator import (
    CENTRES,
    generate,
    ground_truth,
    plan_documents,
)
from diagbase.domaines.controle_technique.demo.layouts import kilometrage
from diagbase.domaines.controle_technique.types import (
    VERDICT_ATTENDU,
    date_validite,
    gravite_max,
)
from diagbase.extraction.pdftext import extract_text


def test_trente_documents_par_defaut():
    assert inspect.signature(generate).parameters["n"].default == 30
    entries = ground_truth()
    assert len(entries) == 30
    assert {e["attendu"]["type_diagnostic"] for e in entries} == {
        "CT_PERIODIQUE",
        "CT_CONTRE_VISITE",
    }
    assert {e["attendu"]["resultat"]["verdict"] for e in entries} == {
        "FAVORABLE",
        "DEFAVORABLE_MAJEURE",
        "DEFAVORABLE_CRITIQUE",
    }


def test_plan_reproductible_et_dependant_de_la_graine():
    assert ground_truth(30, 42, 0.15) == ground_truth(30, 42, 0.15)
    assert ground_truth(30, 42) != ground_truth(30, 7)


def test_erreurs_volontaires_et_alias():
    codes = {
        c.split(":")[0] for seed in (42, 7) for e in ground_truth(60, seed) for c in e["erreurs"]
    }
    assert codes >= {
        "alias_raison_sociale",
        "centre_absent_reference",
        "agrement_expire",
        "resultat_incoherent",
        "kilometrage_en_baisse",
        "premiere_immatriculation_apres_controle",
        "agrement_controleur_invalide",
    }
    for e in ground_truth(30, 42):
        written = e["attendu"]["centre"]["raison_sociale"]
        official = e["canonique"]["centre"]["raison_sociale"]
        assert ("alias_raison_sociale" in e["erreurs"]) == (written != official)


def test_resultat_ecrit_et_defaillances_coherents_sauf_erreur_plantee():
    for e in ground_truth(60, 11):
        r = e["attendu"]["resultat"]
        attendu = VERDICT_ATTENDU[gravite_max([d["gravite"] for d in r["defaillances"]])]
        assert (r["verdict"] == attendu) != ("resultat_incoherent" in e["erreurs"]), e["fichier"]


def test_contre_visites_et_kilometrage_par_vehicule():
    entries = ground_truth(60, 3)
    by_vin: dict[str, list[dict[str, Any]]] = {}
    for e in entries:
        by_vin.setdefault(e["canonique"]["vehicule"]["vin"], []).append(e)
        a = e["attendu"]
        if a["type_diagnostic"] == "CT_CONTRE_VISITE":
            assert a["controle_initial"] is not None and a["controle_initial"] < a["date_controle"]
        initial = a["controle_initial"]
        validite = date_validite(
            a["type_diagnostic"],
            a["resultat"]["verdict"],
            date.fromisoformat(a["date_controle"]),
            date.fromisoformat(initial) if initial else None,
        )
        assert e["date_validite"] == (validite.isoformat() if validite else None)
    assert any(len(v) > 1 for v in by_vin.values())
    for tests in by_vin.values():
        km = [t["canonique"]["vehicule"]["kilometrage"]["valeur"] for t in tests]
        for prev, cur, t in zip(km, km[1:], tests[1:], strict=False):
            if not any(c.startswith("kilometrage_en_baisse") for c in t["erreurs"]):
                assert cur >= prev, t["fichier"]


def test_immatriculations_vin_et_miles_fictifs():
    entries = ground_truth(60, 5)
    for e in entries:
        v = e["attendu"]["vehicule"]
        assert set(v["immatriculation"][:2] + v["immatriculation"][-2:]) & set("IOU")
        assert "Q" in v["vin"]
    units = {e["attendu"]["vehicule"]["kilometrage"]["unite"] for e in entries}
    assert units == {"km", "mi"}
    assert all(e["canonique"]["vehicule"]["kilometrage"]["unite"] == "km" for e in entries)


def test_generation_fichiers_reference_et_formats(tmp_path: Path):
    res = generate(tmp_path, n=12, seed=42, docx_ratio=0.25)
    files = sorted(p.name for p in (tmp_path / "pdf").iterdir())
    assert len(files) == 12
    assert sum(f.endswith(".docx") for f in files) == 3
    with (tmp_path / "reference" / "centres_controle.csv").open(encoding="utf-8") as fh:
        ref = list(csv.DictReader(fh))
    assert {r["raison_sociale"] for r in ref} == {
        c.raison_sociale for c in CENTRES if c.en_reference
    }
    assert any(r["agrement_fin"] for r in ref)
    pdf = next(
        p
        for p in (tmp_path / "pdf").glob("*.pdf")
        if not next(e for e in res.entries if e["fichier"] == p.name)["scanne"]
    )
    texte = extract_text(pdf, ocr_enabled=False).texte
    assert "Document fictif - données synthétiques" in texte
    again = tmp_path / "bis"
    generate(again, n=12, seed=42, docx_ratio=0.25)
    for name in files:
        assert (again / "pdf" / name).read_bytes() == (tmp_path / "pdf" / name).read_bytes()


def test_deux_mises_en_page_et_kilometrage_a_la_francaise():
    assert {c.layout for c in CENTRES} == {"tableau", "formulaire"}
    assert kilometrage({"valeur": 84512.0, "unite": "km"}) == "84 512 km"
    assert kilometrage(None) is None


def test_plan_ne_change_pas_avec_la_part_word():
    a = [(s.vehicule.vin, s.date_controle, s.scanne) for s in plan_documents(30, 42, 0.0)]
    b = [(s.vehicule.vin, s.date_controle, s.scanne) for s in plan_documents(30, 42, 0.3)]
    assert a == b
