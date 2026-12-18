"""Données: types and reference loader of the real estate domain (P1-2, #139)."""

from __future__ import annotations

import sys

import pytest
from sqlalchemy import select

from diagbase import models as m
from diagbase.bootstrap import load_reference, sync_referentiel
from diagbase.domaines.immobilier import extraction as heuristique
from diagbase.domaines.immobilier import reference, types
from diagbase.domaines.immobilier.types import TYPES


def _write_csv(directory) -> None:
    (directory / "biens.csv").write_text(
        "ref_bien,adresse,code_postal,ville,type_bien,annee_construction,surface_m2,lot,"
        "reference_cadastrale\nB1,2 rue X,99000,Valbrune,MAISON,,,,\n",
        encoding="utf-8",
    )
    (directory / "diagnostiqueurs.csv").write_text(
        "raison_sociale,numero_certification,organisme_certificateur,"
        "certification_valide_jusqu_au\nCab,CERT-1,,\n",
        encoding="utf-8",
    )


def test_lists_and_verdicts_match_the_mock_reader() -> None:
    assert [(n, s.key, s.verdict) for n, s in types.LISTS.items()] == list(
        heuristique.VERDICT_LISTS
    )
    assert types.VERDICTS == heuristique.VERDICT_SCALARS


def test_every_type_is_anchored_on_the_visit_date() -> None:
    assert {t.champ_date for t in types.TYPES_DOCUMENT} == {"date_visite"}
    assert [t.code for t in types.TYPES_DOCUMENT] == [code.value for code in TYPES]


def test_reference_is_loaded_only_after_loading(session, tmp_path) -> None:
    assert reference.is_loaded(session) is False
    _write_csv(tmp_path)
    assert reference.load(session, tmp_path) == {"ref_biens": 1, "ref_diagnostiqueurs": 1}
    assert reference.is_loaded(session) is True
    rb = session.scalar(select(m.RefBien))
    assert rb is not None and rb.annee_construction is None and rb.surface is None
    rd = session.scalar(select(m.RefDiagnostiqueur))
    assert rd is not None and rd.certification_valide_jusqu_au is None


def test_missing_files_leave_the_tables_untouched(session, tmp_path) -> None:
    _write_csv(tmp_path)
    reference.load(session, tmp_path)
    empty = tmp_path / "vide"
    empty.mkdir()
    assert reference.load(session, empty) == {"ref_biens": 0, "ref_diagnostiqueurs": 0}
    assert load_reference(session, empty) == (0, 0)
    assert reference.is_loaded(session) is True


def test_bootstrap_writes_every_type_of_the_registry(session) -> None:
    assert sync_referentiel(session) == len(TYPES)
    rows = {r.code: r for r in session.scalars(select(m.TypeDiagnosticRow))}
    for t in types.TYPES_DOCUMENT:
        assert t.validite is not None
        assert rows[t.code].libelle == t.libelle
        assert rows[t.code].regle_validite == t.validite.description


def test_demo_package_imports_the_generator_on_first_use() -> None:
    import diagbase.demo as demo

    assert demo.generate is sys.modules["diagbase.demo.generator"].generate
    with pytest.raises(AttributeError, match="absent"):
        demo.absent  # noqa: B018
