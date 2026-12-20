"""Synthetic invoice demo: reproducible, 30 documents by default, Word and scans, fictitious
suppliers with deliberate name variants (docs/domaines.md §3.2)."""

from __future__ import annotations

import csv
import inspect
from pathlib import Path

from diagbase.demo.docx_render import reading_labels
from diagbase.domaines import DOMAINES
from diagbase.domaines.factures.demo.generator import (
    FOURNISSEURS,
    generate,
    ground_truth,
    plan_documents,
)
from diagbase.domaines.factures.demo.layouts import montant
from diagbase.extraction.pdftext import extract_text


def test_trente_documents_par_defaut():
    assert inspect.signature(generate).parameters["n"].default == 30
    entries = ground_truth()
    assert len(entries) == 30
    types = {e["attendu"]["type_diagnostic"] for e in entries}
    assert types == {"FACTURE", "AVOIR"}


def test_plan_reproductible_et_dependant_de_la_graine():
    assert ground_truth(30, 42, 0.15) == ground_truth(30, 42, 0.15)
    assert ground_truth(30, 42) != ground_truth(30, 7)


def test_erreurs_volontaires_et_alias():
    entries = ground_truth(30, 42)
    codes = {c.split(":")[0] for e in entries for c in e["erreurs"]}
    assert codes >= {
        "alias_raison_sociale",
        "somme_lignes_incoherente",
        "ttc_incoherent",
        "taux_tva_inconnu",
        "echeance_avant_date",
        "doublon_autre_montant",
    }
    for e in entries:
        written = e["attendu"]["fournisseur"]["raison_sociale"]
        official = e["canonique"]["fournisseur"]["raison_sociale"]
        assert ("alias_raison_sociale" in e["erreurs"]) == (written != official)


def test_doublon_meme_numero_autre_montant():
    entries = {e["fichier"]: e for e in ground_truth(30, 42)}
    dup = next(e for e in entries.values() if any("doublon" in c for c in e["erreurs"]))
    orig = entries[next(c for c in dup["erreurs"] if "doublon" in c).split(":")[1]]
    assert dup["attendu"]["numero"] == orig["attendu"]["numero"]
    assert dup["attendu"]["total_ttc"] != orig["attendu"]["total_ttc"]


def test_avoirs_negatifs_avec_facture_d_origine():
    entries = ground_truth(60, 3)
    numeros = {e["attendu"]["numero"] for e in entries}
    avoirs = [e for e in entries if e["attendu"]["type_diagnostic"] == "AVOIR"]
    assert avoirs
    for e in avoirs:
        assert e["attendu"]["total_ttc"]["valeur"] < 0
        assert e["attendu"]["facture_origine"] in numeros


def test_totaux_coherents_sauf_erreur_plantee():
    for e in ground_truth(60, 11):
        a = e["canonique"]
        lignes = round(sum(ln["montant_ht"]["valeur"] for ln in a["lignes"]), 2)
        ht, tva, ttc = (a[k]["valeur"] for k in ("total_ht", "total_tva", "total_ttc"))
        if "somme_lignes_incoherente" not in e["erreurs"]:
            assert abs(lignes - ht) < 0.005, e["fichier"]
        if "ttc_incoherent" not in e["erreurs"]:
            assert abs(ht + tva - ttc) < 0.005, e["fichier"]


def test_generation_fichiers_reference_et_formats(tmp_path: Path):
    res = generate(tmp_path, n=12, seed=42, docx_ratio=0.25)
    files = sorted(p.name for p in (tmp_path / "pdf").iterdir())
    assert len(files) == 12
    assert sum(f.endswith(".docx") for f in files) == 3
    assert res.stats["scannes"] >= 1
    with (tmp_path / "reference" / "fournisseurs.csv").open(encoding="utf-8") as fh:
        ref = list(csv.DictReader(fh))
    assert {r["raison_sociale"] for r in ref} == {
        f.raison_sociale for f in FOURNISSEURS if f.en_reference
    }
    texte_pdf = next(
        p
        for p in (tmp_path / "pdf").glob("*.pdf")
        if not next(e for e in res.entries if e["fichier"] == p.name)["scanne"]
    )
    texte = extract_text(texte_pdf, ocr_enabled=False).texte
    assert "Document fictif - données synthétiques" in texte
    # Reproducible to the byte (text PDF and Word).
    again = tmp_path / "bis"
    generate(again, n=12, seed=42, docx_ratio=0.25)
    for name in files:
        assert (again / "pdf" / name).read_bytes() == (tmp_path / "pdf" / name).read_bytes()


def test_word_lit_les_libelles_de_tous_les_domaines():
    """#186: the Word rendering knows every domain's labels, at rendering time."""
    labels = reading_labels()
    for domain in DOMAINES.values():
        for labs in domain.extraction.reading_labels.values():
            assert set(labs) <= set(labels)
    assert labels == sorted(labels, key=len, reverse=True)


def test_montant_a_la_francaise():
    assert montant(-1234.5) == "-1 234,50"
    assert montant(7) == "7,00"


def test_plan_ne_change_pas_avec_la_part_word():
    a = [(s.numero, s.scanne) for s in plan_documents(30, 42, 0.0)]
    b = [(s.numero, s.scanne) for s in plan_documents(30, 42, 0.3)]
    assert a == b
