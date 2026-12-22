"""``diagbase demo --domaine`` (issue #206, mandate of the project lead): the demo of one
showcase, of several, or of all; without ``--domaine``, real estate only, as before."""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from diagbase import cli
from diagbase import models as m
from diagbase.config import Settings
from diagbase.domaines.factures.modeles import RefFournisseur


@pytest.fixture
def seed_calls(monkeypatch: pytest.MonkeyPatch) -> list[dict[str, Any]]:
    """The real estate demo (``seed_demo``, Données) replaced by a spy: tested elsewhere."""
    import diagbase.demo_seed

    calls: list[dict[str, Any]] = []

    def fake(**kwargs: Any) -> dict[str, int]:
        calls.append(kwargs)
        return {"rapports": kwargs["n"], "deposes": kwargs["n"]}

    monkeypatch.setattr(diagbase.demo_seed, "seed_demo", fake)
    return calls


def reports_of(session: Session, code: str) -> int:
    return (
        session.scalar(select(func.count()).select_from(m.Rapport).where(m.Rapport.domaine == code))
        or 0
    )


def test_demo_of_a_showcase(
    settings: Settings, session: Session, seed_calls: list[dict[str, Any]]
) -> None:
    bilans = cli.demo(["factures"], n_vitrine=4)

    assert list(bilans) == ["factures"]
    assert bilans["factures"]["deposes"] == 4
    assert reports_of(session, "factures") == 4
    statuts = set(session.scalars(select(m.Rapport.statut)))
    assert statuts <= {"COMMITTED", "REVIEW_REQUIRED", "ERROR"}
    assert session.scalar(select(func.count()).select_from(RefFournisseur))
    assert (settings.reference_dir / "fournisseurs.csv").is_file()
    assert seed_calls == []

    # Idempotent: the domain already has reports.
    assert cli.demo(["factures"], n_vitrine=4)["factures"] == {"rapports": 4, "deposes": 0}


def test_demo_of_every_domain_in_registry_order(
    settings: Settings, session: Session, seed_calls: list[dict[str, Any]]
) -> None:
    bilans = cli.demo(["tous"], n=7, n_vitrine=2, run_pipeline=False)

    assert list(bilans) == ["immobilier", "factures", "baux", "controle_technique"]
    assert seed_calls == [{"n": 7, "source": None, "run_pipeline": False}]
    for code in ("factures", "baux", "controle_technique"):
        assert reports_of(session, code) == 2
    assert set(session.scalars(select(m.Rapport.statut))) == {"DISCOVERED"}


def test_demo_from_already_generated_files(
    settings: Settings, session: Session, tmp_path: Path, seed_calls: list[dict[str, Any]]
) -> None:
    from diagbase.domaines import get_domain

    source = tmp_path / "demo"
    get_domain("baux").demo.generate(source / "baux", n=3, seed=1)
    bilans = cli.demo(["baux", "immobilier"], source=source, run_pipeline=False)

    assert list(bilans) == ["immobilier", "baux"]
    assert bilans["baux"]["deposes"] == 3
    assert not (settings.data_dir / "demo-baux").exists()


def test_command_line(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    settings: Settings,
    seed_calls: list[dict[str, Any]],
) -> None:
    called: list[tuple[Any, ...]] = []

    def fake_demo(*args: Any) -> dict[str, dict[str, int]]:
        called.append(args)
        return {"immobilier": {"rapports": 1}, "factures": {"rapports": 2}}

    monkeypatch.setattr(cli, "demo", fake_demo)
    monkeypatch.setattr(sys, "argv", ["diagbase", "demo"])
    cli.main()
    assert called[-1] == (None, 200, 30, None, True)
    assert capsys.readouterr().out == "{'rapports': 1}\n"

    argv = ["diagbase", "demo", "--domaine", "factures", "--domaine", "tous", "--n-vitrine", "5"]
    monkeypatch.setattr(sys, "argv", [*argv, "--sans-pipeline"])
    cli.main()
    assert called[-1] == (["factures", "tous"], 200, 5, None, False)
    assert capsys.readouterr().out == ("immobilier : {'rapports': 1}\nfactures : {'rapports': 2}\n")

    monkeypatch.setattr(sys, "argv", ["diagbase", "demo", "--domaine", "inconnu"])
    with pytest.raises(SystemExit):
        cli.main()
