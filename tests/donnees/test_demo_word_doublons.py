"""Demo set: Word reports and probable duplicate properties (issues #31 and #54)."""

from __future__ import annotations

import io
import zipfile
from pathlib import Path

import docx
import pytest

from diagbase.demo import resultat
from diagbase.domaines.immobilier.demo import generator as g
from diagbase.extraction.service import run_extraction
from diagbase.normalisation import cle_identite_bien, similarity


def test_word_share_and_names() -> None:
    entries = g.ground_truth(n=100, seed=42, docx_ratio=resultat.DEFAULT_DOCX_RATIO)
    word = [e for e in entries if e["fichier"].endswith(".docx")]
    assert len(word) == round(100 * resultat.DEFAULT_DOCX_RATIO)
    assert all(not e["scanne"] for e in word)  # a Word file always has text
    assert len({e["fichier"] for e in entries}) == len(entries)


def test_docx_ratio_is_adjustable() -> None:
    assert not [e for e in g.ground_truth(60, 42, docx_ratio=0) if e["fichier"].endswith(".docx")]
    half = g.ground_truth(60, 42, docx_ratio=0.5)
    assert sum(e["fichier"].endswith(".docx") for e in half) == 30


def test_plan_is_deterministic() -> None:
    a = g.ground_truth(80, 7, docx_ratio=0.2, n_doublons=None)
    assert a == g.ground_truth(80, 7, docx_ratio=0.2, n_doublons=None)
    assert a != g.ground_truth(80, 8, docx_ratio=0.2, n_doublons=None)


def test_default_is_pdf_only_and_unchanged() -> None:
    base = g.ground_truth(80, 7)
    assert all(e["fichier"].endswith(".pdf") and not e["adresse_variante"] for e in base)
    # The Word share / duplicates are drawn after the rest: same documents underneath.
    rich = g.ground_truth(80, 7, docx_ratio=0.2, n_doublons=None)
    assert [e["cabinet"] for e in base] == [e["cabinet"] for e in rich]


def test_reversement_points_to_the_right_file_name() -> None:
    entries = g.ground_truth(n=200, seed=42, docx_ratio=0.15, n_doublons=None)
    names = {e["fichier"] for e in entries}
    for e in entries:
        for code in e["erreurs"]:
            if code.startswith("reversement:"):
                assert code.split(":", 1)[1] in names


def test_generate_writes_valid_word_files_that_extract_like_the_ground_truth(
    tmp_path: Path,
) -> None:
    res = g.generate(tmp_path / "demo", n=24, seed=42, docx_ratio=0.5, n_doublons=0)
    word = [e for e in res.entries if e["fichier"].endswith(".docx")]
    assert len(word) == 12
    from diagbase.config import Settings

    settings = Settings(ai_provider="mock", data_dir=tmp_path / "var")
    for e in word[:4]:
        path = tmp_path / "demo" / "pdf" / e["fichier"]
        docx.Document(str(path))  # opens as a real Word document
        out = run_extraction(path, settings)
        assert e["attendu"]["bien"]["adresse"] in out.sortie_brute
    assert res.stats["word"] == 12
    assert not list((tmp_path / "demo" / "pdf").glob("*.pdf.docx"))


def test_docx_bytes_are_reproducible(tmp_path: Path) -> None:
    one = g.generate(tmp_path / "a", n=12, seed=3, docx_ratio=1.0)
    two = g.generate(tmp_path / "b", n=12, seed=3, docx_ratio=1.0)
    assert one.entries == two.entries
    for e in one.entries:
        if e["fichier"].endswith(".docx"):
            assert (tmp_path / "a/pdf" / e["fichier"]).read_bytes() == (
                tmp_path / "b/pdf" / e["fichier"]
            ).read_bytes()
    sample = next(e["fichier"] for e in one.entries if e["fichier"].endswith(".docx"))
    with zipfile.ZipFile(io.BytesIO((tmp_path / "a/pdf" / sample).read_bytes())) as z:
        assert {i.date_time for i in z.infolist()} == {(2025, 1, 1, 0, 0, 0)}


@pytest.mark.parametrize("n,expected", [(10, 0), (29, 0), (30, 1), (80, 2), (200, 4)])
def test_default_number_of_duplicates(n: int, expected: int) -> None:
    assert g.default_duplicate_count(n) == expected
    planted = [e for e in g.ground_truth(n, 42, n_doublons=None) if e["adresse_variante"]]
    assert len(planted) == expected


def test_duplicates_are_close_but_not_identical_and_ground_truth_keeps_the_real_property() -> None:
    entries = g.ground_truth(n=200, seed=42, docx_ratio=0.15, n_doublons=None)
    planted = [e for e in entries if e["adresse_variante"]]
    assert planted
    for e in planted:
        printed, real = e["attendu"]["bien"], e["canonique"]["bien"]
        assert printed["adresse"] == e["adresse_variante"] != real["adresse"]
        assert printed["code_postal"] == real["code_postal"]
        assert similarity(printed["adresse"], real["adresse"]) >= 0.9
        assert cle_identite_bien(printed["adresse"], printed["code_postal"], printed["lot"]) != (
            cle_identite_bien(real["adresse"], real["code_postal"], real["lot"])
        )
        # The real property has another report, with the address spelt correctly.
        others = [x for x in entries if x["ref_bien"] == e["ref_bien"] and x is not e]
        assert any(x["attendu"]["bien"]["adresse"] == real["adresse"] for x in others)
        assert {x["attendu"]["type_diagnostic"] for x in others} != {
            e["attendu"]["type_diagnostic"]
        }


def test_duplicates_can_be_turned_off() -> None:
    assert not [e for e in g.ground_truth(200, 42) if e["adresse_variante"]]


def test_demo_seed_loads_word_reports_and_leaves_duplicates_to_merge(settings, engine) -> None:
    """End to end: the demo is deposited (PDF and Word), the pipeline runs, and the
    duplicate-detection of the admin screen finds the planted groups."""
    from sqlalchemy import func, select

    from diagbase import models as m
    from diagbase import ops
    from diagbase.db import session_factory
    from diagbase.demo_seed import seed_demo

    out = seed_demo(n=80, settings=settings)
    assert out["deposes"] == 80
    with session_factory()() as s:
        word = s.scalar(
            select(func.count())
            .select_from(m.Rapport)
            .where(m.Rapport.fichier_source.like("%.docx"))
        )
        statuts = dict(
            s.execute(select(m.Rapport.statut, func.count()).group_by(m.Rapport.statut)).all()
        )
        groupes = ops.find_duplicate_biens(s)["nb_groupes"]
    assert word == 12
    assert set(statuts) <= {"COMMITTED", "REVIEW_REQUIRED"}  # none rejected or stuck
    assert groupes >= 2
