"""Synthetic lease demo: reproducible, 30 documents by default, 2 layouts, Word and scans,
fictitious landlords with deliberate name variants (docs/domaines.md §3.2)."""

from __future__ import annotations

import csv
import inspect
from datetime import date
from pathlib import Path

from diagbase.domaines.baux.demo.generator import (
    BAILLEURS,
    add_months,
    generate,
    ground_truth,
    plan_documents,
)
from diagbase.domaines.baux.demo.layouts import fmt_mesure, montant
from diagbase.domaines.baux.types import DEPOT_MAX_MOIS, DUREE_MIN_MOIS
from diagbase.extraction.pdftext import extract_text


def test_trente_documents_par_defaut_deux_types_deux_mises_en_page():
    assert inspect.signature(generate).parameters["n"].default == 30
    specs = plan_documents(30, 42, 0.0)
    assert len(specs) == 30
    assert {s.type_doc for s in specs} == {"BAIL_VIDE", "BAIL_MEUBLE"}
    assert {s.bailleur.layout for s in specs} == {"tableau", "formulaire"}


def test_plan_reproductible_et_dependant_de_la_graine():
    assert ground_truth(30, 42, 0.15) == ground_truth(30, 42, 0.15)
    assert ground_truth(30, 42) != ground_truth(30, 7)


def test_ecritures_des_loyers_et_des_durees():
    entries = ground_truth(60, 42)
    units = {e["attendu"]["loyer_hc"]["unite"] for e in entries}
    assert units == {"€/mois", "€/an"}
    durees = {e["attendu"]["duree"]["unite"] for e in entries}
    assert {"mois", "ans"} <= durees
    for e in entries:
        assert e["canonique"]["loyer_hc"]["unite"] == "€/mois"
        assert e["canonique"]["duree"]["unite"] == "mois"


def test_erreurs_volontaires_et_alias():
    entries = ground_truth(30, 42)
    codes = {c for e in entries for c in e["erreurs"]}
    assert codes >= {
        "alias_nom_bailleur",
        "depot_excessif",
        "duree_trop_courte",
        "forfait_bail_vide",
        "date_effet_incoherente",
        "loyer_m2_implausible",
    }
    for e in entries:
        written, official = e["attendu"]["bailleur"]["nom"], e["canonique"]["bailleur"]["nom"]
        assert ("alias_nom_bailleur" in e["erreurs"]) == (written != official)
        if "forfait_bail_vide" in e["erreurs"]:
            assert e["attendu"]["type_diagnostic"] == "BAIL_VIDE"


def test_termes_conformes_sauf_erreur_plantee():
    for e in ground_truth(60, 11):
        c, t = e["canonique"], e["attendu"]["type_diagnostic"]
        loyer, depot = c["loyer_hc"]["valeur"], c["depot_garantie"]["valeur"]
        if "depot_excessif" not in e["erreurs"]:
            assert depot <= DEPOT_MAX_MOIS[t] * loyer + 0.01, e["fichier"]
        if "duree_trop_courte" not in e["erreurs"]:
            assert c["duree"]["valeur"] >= DUREE_MIN_MOIS[t], e["fichier"]
        if "forfait_bail_vide" not in e["erreurs"] and t == "BAIL_VIDE":
            assert c["modalite_charges"] == "PROVISION"
        if "date_effet_incoherente" not in e["erreurs"]:
            assert c["date_effet"] >= c["date_signature"]
        if "loyer_m2_implausible" not in e["erreurs"]:
            assert 3 <= loyer / c["logement"]["surface"]["valeur"] <= 60, e["fichier"]
        assert (
            e["date_fin"]
            == add_months(
                date.fromisoformat(c["date_effet"]), int(c["duree"]["valeur"])
            ).isoformat()
        )


def test_generation_fichiers_reference_et_formats(tmp_path: Path):
    res = generate(tmp_path, n=12, seed=43, docx_ratio=0.25)
    files = sorted(p.name for p in (tmp_path / "pdf").iterdir())
    assert len(files) == 12
    assert sum(f.endswith(".docx") for f in files) == 3
    assert res.stats["scannes"] >= 1
    with (tmp_path / "reference" / "bailleurs.csv").open(encoding="utf-8") as fh:
        ref = list(csv.DictReader(fh))
    assert {r["nom"] for r in ref} == {b.nom for b in BAILLEURS if b.en_reference}
    texte_pdf = next(
        p
        for p in (tmp_path / "pdf").glob("*.pdf")
        if not next(e for e in res.entries if e["fichier"] == p.name)["scanne"]
    )
    texte = extract_text(texte_pdf, ocr_enabled=False).texte
    assert "Document fictif - données synthétiques" in texte
    assert "état des risques et pollutions" in texte  # the appendices are quoted
    # Reproducible to the byte (text PDF and Word).
    again = tmp_path / "bis"
    generate(again, n=12, seed=43, docx_ratio=0.25)
    for name in files:
        assert (again / "pdf" / name).read_bytes() == (tmp_path / "pdf" / name).read_bytes()


def test_mise_en_forme():
    assert montant(7800) == "7 800,00"
    assert fmt_mesure({"valeur": 48.5, "unite": "m²"}) == "48,5 m²"
    assert fmt_mesure({"valeur": 650, "unite": "€/mois"}, money=True) == "650,00 €/mois"
    assert fmt_mesure(None) is None


def test_plan_ne_change_pas_avec_la_part_word():
    a = [(s.fichier.split(".")[0], s.scanne) for s in plan_documents(30, 42, 0.0)]
    b = [(s.fichier.split(".")[0], s.scanne) for s in plan_documents(30, 42, 0.3)]
    assert a == b
