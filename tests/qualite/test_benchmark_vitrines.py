"""The benchmark of a showcase (issue #206, P3-3): the simulated reviewer and the words of
the report come from the domain (``BenchmarkSpec``), not from real estate."""

from __future__ import annotations

import dataclasses
import importlib.util
from pathlib import Path
from typing import Any

import pytest

from diagbase import benchmark, db
from diagbase.benchmark_domaine import ReportTexts, same_value
from diagbase.domaines import DOMAINES, get_domain

# Words of the real estate report that a showcase's report must never say.
IMMOBILIER = (
    "cabinet",
    "v_diagnostics_complets",
    "Par type de diagnostic",
    "Diagnostics versés",
    "classe énergie",
    "points de contrôle",
)


@pytest.fixture(autouse=True)
def fresh_engine(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(db, "_engine", None)


def test_same_value() -> None:
    assert same_value("Pap.  Ventelune ", "pap. VENTELUNE")
    assert not same_value("Pap. Ventelune", "Papeterie Ventelune")
    assert same_value(12, 12.0000001)
    assert not same_value(12, 12.5)
    assert not same_value(None, None)


def test_every_domain_has_its_own_words() -> None:
    for code, domain in DOMAINES.items():
        texts = domain.benchmark.report
        assert isinstance(texts, ReportTexts)
        assert texts.limits, code
        if code != "immobilier":
            joined = " ".join(str(v) for v in dataclasses.astuple(texts))
            assert not [w for w in IMMOBILIER if w in joined], code


def test_report_of_a_showcase_speaks_of_its_documents(tmp_path: Path) -> None:
    res = benchmark.run(tmp_path / "bench", n=6, seed=42, domaine="factures")
    md = benchmark.to_markdown(res)

    assert "### Par type de document" in md
    assert "Factures versées (vue `v_factures`)" in md
    assert "| Champ | Exact | Factures |" in md
    assert "Les lignes de facture sont appariées par leur code imprimé" in md
    assert "Montants au centime près." in md
    assert not [w for w in IMMOBILIER if w in md]
    assert res.revue["statuts_finaux"]
    assert sum(res.revue["statuts_finaux"].values()) == 6


def test_simulated_reviewer_follows_the_domain(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Real estate, 12 reports, seed 42: one variant remembered, one missing field typed.
    A copy of the domain that compares nothing alike and types nothing: neither happens."""
    immo = get_domain("immobilier")
    res = benchmark.run(tmp_path / "immo", n=12, seed=42)
    assert res.revue["decisions"] == {"reference_alias": 1, "manuel": 1}
    assert res.revue["statuts_finaux"] == {"COMMITTED": 12}

    calls: list[tuple[Any, Any]] = []

    def never(a: Any, b: Any) -> bool:
        calls.append((a, b))
        return False

    strict = dataclasses.replace(immo.benchmark, values_match=never, manual_fields=())
    monkeypatch.setitem(
        DOMAINES, "strict", dataclasses.replace(immo, code="strict", benchmark=strict)
    )
    monkeypatch.setattr(db, "_engine", None)
    res = benchmark.run(tmp_path / "strict", n=12, seed=42, domaine="strict")

    assert calls
    # No variant remembered: the other report with the same variant is opened too.
    assert res.revue["decisions"] == {"reference": 2}
    assert res.revue["alias"] == 0
    # The report whose missing field nobody typed stays in review.
    assert res.revue["statuts_finaux"].get("REVIEW_REQUIRED") == 1


# --- scripts/compare_resultats.py --domaine -------------------------------------------------


def _compare() -> Any:
    chemin = Path(__file__).resolve().parents[2] / "scripts" / "compare_resultats.py"
    spec = importlib.util.spec_from_file_location("compare_resultats", chemin)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_compare_one_domain_of_a_report_of_several(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    script = _compare()
    seul = "# Résultats du benchmark\n\nGénéré le 01/12/2026 en 170 s.\n| scans | 98,8 % |\n"
    plusieurs = (
        "# Résultats du benchmark\n\nGénéré le 22/12/2026 en 200 s.\n## Synthèse\n\n"
        "# Résultats du benchmark — Diagnostics immobiliers\n\nGénéré le 22/12/2026 en 171 s.\n"
        "| scans | 98,8 % |\n# Résultats du benchmark — Factures fournisseurs\n\n| x | 1 |\n"
    )
    avant, apres = tmp_path / "avant.md", tmp_path / "apres.md"
    avant.write_text(seul)
    apres.write_text(plusieurs)
    assert script.main(["--domaine", "immobilier", str(avant), str(apres)]) == 0
    assert "identiques" in capsys.readouterr().out
    assert script.main([str(avant), str(apres)]) == 1
    capsys.readouterr()
    apres.write_text(plusieurs.replace("98,8", "98,4"))
    assert script.main(["--domaine", "immobilier", str(avant), str(apres)]) == 1
    assert "+| scans | 98,4 % |" in capsys.readouterr().out
    # A domain absent from both reports: each report is compared whole.
    assert script.section(seul, "Domaine absent") == seul
