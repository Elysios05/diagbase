"""Issue #219: the benchmark measures a domain without any reference (``--sans-reference``)."""

from __future__ import annotations

from diagbase.benchmark import command_line, run, to_markdown


def test_benchmark_sans_reference(tmp_path, monkeypatch) -> None:
    from diagbase import db

    monkeypatch.setattr(db, "_engine", None)
    res = run(tmp_path / "bench", n=6, seed=3, domaine="baux", sans_reference=True)
    assert res.sans_reference
    assert sum(res.pipeline["statuts"].values()) == 6
    # Empty registries: every report says « non vérifié », none is blocked for that alone.
    assert res.revue["non_verifies"] >= 1
    assert res.revue["references_apprises"] >= 0
    md = to_markdown(res)
    assert "--sans-reference" in command_line([res]) and "--sans-reference" in md
    assert "| Référence | **aucune**" in md
    assert "Entrées apprises par la revue" in md


def test_benchmark_avec_reference_inchange(tmp_path, monkeypatch) -> None:
    from diagbase import db

    monkeypatch.setattr(db, "_engine", None)
    res = run(tmp_path / "bench", n=4, seed=3, domaine="baux")
    md = to_markdown(res)
    assert not res.sans_reference and "non_verifies" not in res.revue
    assert "--sans-reference" not in md and "| Référence |" not in md
