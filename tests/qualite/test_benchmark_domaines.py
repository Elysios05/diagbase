"""``scripts/benchmark.py --domaine``: domains measured through the registry (issue #185)."""

from __future__ import annotations

import dataclasses
from pathlib import Path
from typing import Any

import pytest

from diagbase import benchmark
from diagbase.benchmark import Rapport, markdown_domaines, ordered_domains, run, run_domaines
from diagbase.domaines import DOMAINES, get_domain


@pytest.fixture
def fictif(monkeypatch: pytest.MonkeyPatch) -> str:
    """A second domain (a copy of real estate) that declares no optional measure."""
    immo = get_domain("immobilier")
    other = dataclasses.replace(
        immo,
        code="fictif",
        libelle="Domaine fictif",
        benchmark=dataclasses.replace(immo.benchmark, options=frozenset()),
    )
    monkeypatch.setitem(DOMAINES, "fictif", other)
    return "fictif"


def test_ordered_domains_follow_the_registry(fictif: str) -> None:
    assert ordered_domains() == ["immobilier", "factures", "baux", "controle_technique", "fictif"]
    assert ordered_domains(["fictif", "immobilier"]) == ["immobilier", "fictif"]
    assert ordered_domains(["fictif"]) == ["fictif"]
    with pytest.raises(KeyError):
        ordered_domains(["inconnu"])


def test_optional_measures_only_go_to_the_domains_that_declare_them(
    fictif: str, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    calls: list[dict[str, Any]] = []

    def fake_run(work: Path, **kwargs: Any) -> Rapport:
        calls.append({"work": work, **kwargs})
        return Rapport(domaine=kwargs["domaine"])

    monkeypatch.setattr(benchmark, "run", fake_run)
    rapports = run_domaines(tmp_path, None, n=5, seed=1, liasses=3, scans_abimes=2)

    assert [r.domaine for r in rapports] == [
        "immobilier",
        "factures",
        "baux",
        "controle_technique",
        "fictif",
    ]
    assert calls[0] == {
        "work": tmp_path / "immobilier",
        "domaine": "immobilier",
        "n": 5,
        "seed": 1,
        "liasses": 3,
        "scans_abimes": 2,
    }
    # The showcases get their own count (30 by default, issue #206), not the flagship's.
    for call, code in zip(
        calls[1:], ("factures", "baux", "controle_technique", "fictif"), strict=True
    ):
        assert call == {"work": tmp_path / code, "domaine": code, "n": 30, "seed": 1}
    calls.clear()
    run_domaines(tmp_path, ["factures"], n_vitrine=7, n=5, seed=1)
    assert calls == [{"work": tmp_path / "factures", "domaine": "factures", "n": 7, "seed": 1}]


def test_run_refuses_an_undeclared_option(fictif: str, tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="liasses"):
        run(tmp_path / "bench", n=2, seed=1, liasses=1, domaine=fictif)


def test_markdown_of_one_or_several_domains(
    fictif: str, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    from diagbase import db

    monkeypatch.setattr(db, "_engine", None)
    res = run(tmp_path / "bench", n=4, seed=3)
    seul = benchmark.to_markdown(res)

    # One domain: exactly its report, as before the domains (docs/resultats.md unchanged).
    assert markdown_domaines([res]) == seul
    assert seul.startswith("# Résultats du benchmark\n")
    assert "`python scripts/benchmark.py --n 4 --seed 3`" in seul

    # Restricted run: the command line says which domain.
    assert "`python scripts/benchmark.py --domaine immobilier --n 4" in markdown_domaines(
        [res], restricted=True
    )

    # Several domains: a head with the command and one summary row per domain, then one
    # report after the other, in the given order, titled by domain (issue #206).
    autre = dataclasses.replace(res, domaine=fictif, n=2)
    md = markdown_domaines([res, autre])
    titles = [line for line in md.splitlines() if line.startswith("# ")]
    assert titles == [
        "# Résultats du benchmark",
        "# Résultats du benchmark — Diagnostics immobiliers",
        "# Résultats du benchmark — Domaine fictif",
    ]
    assert md.count("## En bref") == 2
    assert md.count("`python scripts/benchmark.py --n 4 --n-vitrine 2 --seed 3`") == 3
    head = md.split("# Résultats du benchmark — ")[0]
    assert "## Synthèse" in head
    assert "| Diagnostics immobiliers | 4 |" in head
    assert "| Domaine fictif | 2 |" in head


def test_command_line() -> None:
    def rapport(code: str, n: int, **kw: Any) -> Rapport:
        return Rapport(domaine=code, n=n, seed=42, **kw)

    immo = rapport("immobilier", 200, liasses={"n": 10}, scans_abimes={"n": 20})
    factures, baux = rapport("factures", 30), rapport("baux", 30)
    assert benchmark.command_line([immo, factures, baux]) == (
        "python scripts/benchmark.py --n 200 --seed 42 --liasses 10 --scans-abimes 20"
    )
    assert benchmark.command_line([factures], restricted=True) == (
        "python scripts/benchmark.py --domaine factures --seed 42"
    )
    assert benchmark.command_line([rapport("baux", 12)], restricted=True) == (
        "python scripts/benchmark.py --domaine baux --n-vitrine 12 --seed 42"
    )
    assert benchmark.command_line([immo], restricted=True) == (
        "python scripts/benchmark.py --domaine immobilier --n 200 --seed 42 --liasses 10 "
        "--scans-abimes 20"
    )
