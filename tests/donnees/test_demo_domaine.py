"""P1-6b: the real estate demo sits behind the domain contract (docs/domaines.md §3.1)."""

from __future__ import annotations

import ast
import importlib
from pathlib import Path

import pytest

import diagbase.demo_seed as demo_seed
from diagbase.domaines import get_domain
from diagbase.domaines.immobilier.demo import generator, layouts, liasses

ROOT = Path(__file__).resolve().parents[2]
GENERIC = ("pdf", "assemblage", "resultat", "scan")


def test_registry_gives_the_real_estate_generator() -> None:
    assert get_domain("immobilier").demo.generate is generator.generate
    assert demo_seed.DEMO_DOMAIN == "immobilier"


@pytest.mark.parametrize(
    ("old", "new"),
    [("generator", generator), ("layouts", layouts), ("liasses", liasses)],
)
def test_old_modules_re_export_the_moved_objects(old: str, new: object) -> None:
    shim = importlib.import_module(f"diagbase.demo.{old}")
    moved = [n for n in vars(new) if not n.startswith("__") and hasattr(shim, n)]
    assert moved
    for name in moved:
        if name in vars(shim):
            assert getattr(shim, name) is getattr(new, name), name


def test_generic_names_still_reachable_from_the_old_modules() -> None:
    from diagbase.demo import generator as old_generator
    from diagbase.demo import layouts as old_layouts
    from diagbase.demo import liasses as old_liasses
    from diagbase.demo import resultat

    assert old_generator.DEFAULT_DOCX_RATIO == resultat.DEFAULT_DOCX_RATIO == 0.15
    assert old_generator.GenerationResult is resultat.GenerationResult
    assert old_generator.compute_stats is resultat.compute_stats
    assert old_layouts.fr_num(64.5) == "64,5"
    assert old_layouts.FOOTER.startswith("Document fictif")
    assert old_liasses.OUVERTURES == ("aucune", "garde", "garde_sommaire")


@pytest.mark.parametrize("module", GENERIC)
def test_generic_demo_modules_know_no_domain(module: str) -> None:
    tree = ast.parse((ROOT / "diagbase" / "demo" / f"{module}.py").read_text(encoding="utf-8"))
    imported = {
        node.module for node in ast.walk(tree) if isinstance(node, ast.ImportFrom) and node.module
    } | {a.name for node in ast.walk(tree) if isinstance(node, ast.Import) for a in node.names}
    project = sorted(name for name in imported if name.startswith("diagbase"))
    assert all(name.startswith("diagbase.demo.") for name in project), project


def test_default_duplicate_count_is_generic() -> None:
    from diagbase.demo.resultat import default_duplicate_count

    assert [default_duplicate_count(n) for n in (10, 30, 80, 200, 1000)] == [0, 1, 2, 4, 4]


def test_script_generates_through_the_registry(tmp_path: Path, capsys) -> None:
    import runpy

    script = runpy.run_path(str(ROOT / "scripts" / "generer_demo.py"))
    assert script["DOMAINE"] == "immobilier"
    assert script["main"](["--out", str(tmp_path), "--n", "3", "--seed", "1", "--word", "0"]) == 0
    assert len(list((tmp_path / "pdf").glob("rapport_*.pdf"))) == 3
    assert "3 rapports générés" in capsys.readouterr().out
