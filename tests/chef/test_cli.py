from __future__ import annotations

import sys

from sqlalchemy import select

from diagbase import cli
from diagbase import models as m


def _run(monkeypatch, *args):
    monkeypatch.setattr(sys, "argv", ["diagbase", *args])
    cli.main()


def test_init_sans_comptes_de_demo_puis_creer_compte(settings, monkeypatch, capsys):
    from diagbase.db import make_engine, session_factory, set_engine

    set_engine(make_engine(settings.database_url))
    _run(monkeypatch, "init")
    with session_factory()() as s:
        assert s.scalars(select(m.Utilisateur)).all() == []  # safe default
    _run(
        monkeypatch,
        "creer-compte",
        "--login",
        "chef",
        "--nom",
        "Cheffe",
        "--mot-de-passe",
        "Premier-2026x",
    )
    assert "Compte chef (admin) créé" in capsys.readouterr().out
    monkeypatch.setenv("DIAGBASE_DEMO_ACCOUNTS", "true")
    from diagbase.config import get_settings

    get_settings.cache_clear()
    _run(monkeypatch, "init")
    with session_factory()() as s:
        logins = sorted(u.login for u in s.scalars(select(m.Utilisateur)))
        chef = s.scalar(select(m.Utilisateur).where(m.Utilisateur.login == "chef"))
    assert logins == ["admin", "chef", "lecteur", "relecteur"]
    assert chef.role == "admin" and chef.mdp_a_changer
