"""Backup, restore and journal purge (issue #30). Synthetic data only."""

from __future__ import annotations

import argparse
from datetime import timedelta
from pathlib import Path

import pytest
from sqlalchemy import func, select
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from diagbase import models as m
from diagbase import sauvegarde
from diagbase.config import Settings
from diagbase.db import make_engine
from diagbase.sauvegarde import SauvegardeError, purger_journal, restaurer, sauvegarder


def _count(session: Session) -> int:
    return session.scalar(select(func.count()).select_from(m.Journal)) or 0


def test_sauvegarde_puis_restauration_sqlite(
    settings: Settings, engine: Engine, session: Session, tmp_path: Path
) -> None:
    session.add(m.Journal(evenement="avant", acteur="test"))
    session.commit()
    fichier = sauvegarder(settings.database_url, tmp_path / "sv")
    assert fichier.exists()

    session.add(m.Journal(evenement="apres", acteur="test"))
    session.commit()
    assert _count(session) == 2

    restaurer(settings.database_url, fichier)
    session.expire_all()
    assert [j.evenement for j in session.scalars(select(m.Journal))] == ["avant"]

    # the backup file is a usable database on its own
    copie = make_engine(f"sqlite:///{fichier}")
    with Session(copie) as s2:
        assert _count(s2) == 1
    copie.dispose()


def test_restauration_refuse_un_fichier_invalide(settings: Settings, tmp_path: Path) -> None:
    faux = tmp_path / "faux.sqlite"
    faux.write_text("pas une base")
    with pytest.raises(SauvegardeError, match="valide"):
        restaurer(settings.database_url, faux)
    with pytest.raises(SauvegardeError, match="introuvable"):
        restaurer(settings.database_url, tmp_path / "absent")


def test_postgres_sans_outil_message_clair(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setattr(sauvegarde.shutil, "which", lambda _n: None)
    with pytest.raises(SauvegardeError, match="pg_dump"):
        sauvegarder("postgresql+psycopg://u:p@localhost/x", tmp_path)
    with pytest.raises(SauvegardeError, match="pg_restore"):
        fichier = tmp_path / "x.dump"
        fichier.write_bytes(b"")
        restaurer("postgresql+psycopg://u:p@localhost/x", fichier)


def _remplir(session: Session) -> None:
    vieux = m.utcnow() - timedelta(days=400)
    recent = m.utcnow() - timedelta(days=10)
    for evenement, quand in [
        ("transition", vieux),
        ("transition", vieux),
        ("reclassement", vieux),
        ("annulation_fusion", vieux),
        ("transition", recent),
    ]:
        session.add(m.Journal(evenement=evenement, acteur="test", horodatage=quand))
    session.add(
        m.Fusion(
            entite="bien",
            source_id=1,
            cible_id=2,
            acteur="test",
            avant={},
            apres={},
            fusionne_le=vieux,
        )
    )
    session.commit()


def test_purge_garde_reclassement_fusions_et_recent(session: Session) -> None:
    _remplir(session)
    assert purger_journal(session, 365, simulation=True) == 2
    assert _count(session) == 5  # simulation deletes nothing
    assert purger_journal(session, 365) == 2
    session.commit()
    restants = sorted(j.evenement for j in session.scalars(select(m.Journal)))
    assert restants == ["annulation_fusion", "reclassement", "transition"]
    assert session.scalar(select(func.count()).select_from(m.Fusion)) == 1


def test_conservation_par_defaut_un_an(settings: Settings) -> None:
    # Décision du 9 déc : le journal est conservé un an par défaut.
    assert settings.journal_retention_days == 365


def test_purge_desactivee_a_zero(session: Session) -> None:
    _remplir(session)
    assert purger_journal(session, 0) == 0
    assert _count(session) == 5


def test_commandes_cli(
    settings: Settings, engine: Engine, session: Session, tmp_path: Path
) -> None:
    _remplir(session)
    ns = argparse.Namespace
    assert sauvegarde.run_cli(ns(cmd="purge-journal", jours=0, simulation=False)) == 0
    assert _count(session) == 5  # 0 day: purge disabled, nothing deleted
    # no duration given: default retention (365 days)
    assert sauvegarde.run_cli(ns(cmd="purge-journal", jours=None, simulation=False)) == 0
    session.expire_all()
    assert _count(session) == 3
    assert sauvegarde.run_cli(ns(cmd="sauvegarde", dossier=tmp_path / "sv")) == 0
    assert len(list((tmp_path / "sv").glob("*.sqlite"))) == 1
    assert sauvegarde.run_cli(ns(cmd="restauration", fichier=tmp_path, oui=False)) == 2
