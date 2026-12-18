"""Translator cut into a generic engine and domain rules (docs/domaines.md, P1-7, #146).

The real estate behaviour itself is frozen by the fingerprints (``tests/qualite``) and the
existing translator tests; here we check the seams: a domain other than real estate drives
the engine, the guard, the dictionary, the suggestions and the variants, and the former
names stay importable from their old modules until P1-10.
"""

from __future__ import annotations

import importlib
import subprocess
import sys
from typing import Any

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session

from diagbase.domaines import get_domain
from diagbase.domaines.contrat import ViewSpec
from diagbase.domaines.immobilier import questions as immo
from diagbase.nlsql import moteur, translator
from diagbase.nlsql.dictionary import build_value_dictionary
from diagbase.nlsql.domaine import Analysis, QuestionSpec
from diagbase.nlsql.guard import check_sql
from diagbase.nlsql.suggestions import suggerer
from diagbase.nlsql.variantes import text_filters
from diagbase.views import VIEW_NAME

# ---------------------------------------------------------------------------------------
# A small fake domain (invoices), only for these tests.


def _detect_supplier(a: Analysis, dictionary: dict[str, Any]) -> None:
    if "papeterie" in a.folded:
        a.add(moteur.eq_or_in("fournisseur", ["Papeterie Sud"]), "du fournisseur Papeterie Sud")


def _detect_shape(a: Analysis, dictionary: dict[str, Any]) -> None:
    moteur.detect_shape(a, [(r"par\s+fournisseurs?", "fournisseur", "fournisseur")])


FACTURES = QuestionSpec(
    subject="des factures fournisseurs",
    examples=("Combien de factures ?", "Quelles factures à {ville} ?"),
    dictionary_columns=("fournisseur",),
    date_columns=("date_facture",),
    expert_columns=("facture_id", "fournisseur"),
    detectors=(_detect_supplier, _detect_shape),
    columns_for=lambda types: ["facture_id", "fournisseur", "montant"],
    variant_columns=("fournisseur",),
)
VUE_FACTURES = ViewSpec(
    name="v_factures",
    columns={"facture_id": "identifiant", "fournisseur": "nom du fournisseur"},
    sql=lambda dialect, version: "",
    version=1,
)


def test_engine_runs_the_detectors_of_the_domain() -> None:
    t = translator.translate_mock(
        "Factures de la papeterie", {}, "sqlite", questions=FACTURES, view=VUE_FACTURES
    )
    assert t.comprise
    assert "FROM v_factures" in t.sql
    assert "fournisseur = 'Papeterie Sud'" in t.sql
    assert "montant" in t.sql
    assert "du fournisseur Papeterie Sud" in t.reformulation
    # The real estate rules are not applied to another domain.
    t = translator.translate_mock(
        "DPE de classe F", {}, "sqlite", questions=FACTURES, view=VUE_FACTURES
    )
    assert not t.comprise
    assert "classe" not in t.sql


def test_engine_groups_with_the_patterns_of_the_domain() -> None:
    t = moteur.translate_with("Combien par fournisseur ?", {}, "sqlite", FACTURES, "v_factures")
    assert "GROUP BY fournisseur" in t.sql
    assert t.reformulation.startswith("J'ai compris : Nombre de diagnostics par fournisseur")


def test_default_domain_is_real_estate() -> None:
    q = "Quels DPE de classe F ou G à Valbrune ?"
    dico = {"valeurs": {"ville": ["Valbrune"]}}
    default = translator.translate_mock(q, dico, "sqlite")
    explicit = translator.translate_mock(
        q, dico, "sqlite", questions=immo.QUESTIONS, view=get_domain("immobilier").view
    )
    assert default == explicit
    assert get_domain("immobilier").questions is immo.QUESTIONS


def test_real_estate_detectors_keep_their_order() -> None:
    names = [d.__name__ for d in immo.QUESTIONS.detectors]
    assert names == [
        "detect_types",
        "detect_classes",
        "detect_cities",
        "detect_place",
        "detect_validity",
        "detect_results",
        "detect_years",
        "detect_shape",
    ]


def test_system_prompt_uses_subject_and_view_of_the_domain() -> None:
    prompt = translator.system_prompt({}, "sqlite", 100, questions=FACTURES, view=VUE_FACTURES)
    assert "sur des factures fournisseurs en SQL" in prompt
    assert "Vue autorisée : v_factures" in prompt
    assert "- fournisseur : nom du fournisseur" in prompt
    assert VIEW_NAME not in prompt
    assert "des diagnostics immobiliers" in translator.system_prompt({}, "sqlite")


# ---------------------------------------------------------------------------------------
# Guard


def test_guard_allows_only_the_view_given() -> None:
    ok = check_sql("SELECT fournisseur FROM v_factures", "sqlite", 10, view="v_factures")
    assert ok.ok, ok.motif
    refus = check_sql(f"SELECT * FROM {VIEW_NAME}", "sqlite", 10, view="v_factures")
    assert not refus.ok
    assert refus.motif is not None and "Seule la vue v_factures" in refus.motif
    # Default: the real estate view, as before.
    assert check_sql(f"SELECT * FROM {VIEW_NAME}", "sqlite", 10).ok
    assert not check_sql("SELECT * FROM v_factures", "sqlite", 10).ok


def test_guard_scope_check_uses_the_view_given() -> None:
    sql = f"WITH x AS (SELECT * FROM {VIEW_NAME}) SELECT * FROM x"
    refus = check_sql(sql, "sqlite", 10, view="v_factures")
    assert not refus.ok
    assert refus.motif is not None and "v_factures" in refus.motif


# ---------------------------------------------------------------------------------------
# Dictionary, suggestions, variants


def test_dictionary_reads_columns_and_view_of_the_domain(session: Session) -> None:
    session.execute(
        text("CREATE TABLE v_factures (fournisseur TEXT, date_facture TEXT, montant REAL)")
    )
    session.execute(
        text(
            "INSERT INTO v_factures VALUES ('Papeterie Sud', '2026-01-03', 10),"
            " ('Atelier Nord', '2026-02-01', 20), (NULL, '2026-03-01', 5)"
        )
    )
    dico = build_value_dictionary(session, questions=FACTURES, view="v_factures")
    assert dico["valeurs"] == {"fournisseur": ["Atelier Nord", "Papeterie Sud"]}
    assert dico["dates"] == {"date_facture_min": "2026-01-03", "date_facture_max": "2026-03-01"}
    assert dico["nb_diagnostics"] == 3


def test_suggestions_use_the_examples_of_the_domain() -> None:
    dico = {"valeurs": {"ville": ["Valbrune"]}, "alias": {}}
    textes = [s["texte"] for s in suggerer(None, "factures", dictionnaire=dico, questions=FACTURES)]
    assert textes == ["Combien de factures ?"]
    textes = [
        s["texte"] for s in suggerer(None, "Quelles val", dictionnaire=dico, questions=FACTURES)
    ]
    assert "Quelles factures à Valbrune ?" in textes
    assert all("DPE" not in t for t in textes)


def test_variants_use_the_columns_given() -> None:
    sql = "SELECT * FROM v WHERE fournisseur = 'Papeterie' AND ville = 'Valbrune'"
    assert [f.colonne for f in text_filters(sql, "sqlite", ("fournisseur",))] == ["fournisseur"]
    assert [f.colonne for f in text_filters(sql, "sqlite")] == ["ville"]


# ---------------------------------------------------------------------------------------
# Former names, re-exported until P1-10


@pytest.mark.parametrize(
    ("module", "name", "new_home"),
    [
        ("diagbase.nlsql.translator", "TYPE_PATTERNS", immo),
        ("diagbase.nlsql.translator", "GROUP_PATTERNS", immo),
        ("diagbase.nlsql.translator", "CLASS_RE", immo),
        ("diagbase.nlsql.translator", "fold", moteur),
        ("diagbase.nlsql.translator", "Traduction", moteur),
        ("diagbase.nlsql.translator", "GENERAL_LIMIT", moteur),
        ("diagbase.nlsql.dictionary", "DICTIONARY_COLUMNS", immo),
        ("diagbase.nlsql.dictionary", "DATE_COLUMNS", immo),
        ("diagbase.nlsql.expert", "DEFAULT_COLUMNS", immo),
        ("diagbase.nlsql.expert", "LIKE_ESCAPE", moteur),
        ("diagbase.nlsql.suggestions", "QUESTIONS_TYPES", immo),
        ("diagbase.nlsql.variantes", "VARIANT_COLUMNS", immo),
    ],
)
def test_former_names_are_re_exported(module: str, name: str, new_home: Any) -> None:
    assert getattr(importlib.import_module(module), name) is getattr(new_home, name)


def test_former_private_names_still_work() -> None:
    assert translator._Analyse is Analysis
    assert translator._columns(["DPE"]) == immo.columns_for(["DPE"])


@pytest.mark.parametrize(
    "module",
    [
        "diagbase.nlsql.moteur",
        "diagbase.nlsql.domaine",
        "diagbase.nlsql.translator",
        "diagbase.nlsql.expert",
        "diagbase.nlsql.dictionary",
        "diagbase.domaines.immobilier.questions",
    ],
)
def test_module_imports_alone(module: str) -> None:
    """No import cycle between the engine, the contract and the real estate rules."""
    subprocess.run([sys.executable, "-c", f"import {module}"], check=True)


def test_engine_imports_no_domain() -> None:
    code = (
        "import sys, diagbase.nlsql.moteur; "
        "assert not [m for m in sys.modules if m.startswith('diagbase.domaines')]"
    )
    subprocess.run([sys.executable, "-c", code], check=True)
