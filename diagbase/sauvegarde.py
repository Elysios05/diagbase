"""Backup, restore and journal purge (issue #30).

SQLite: consistent copy through the ``sqlite3`` backup API (safe while the app runs).
PostgreSQL: ``pg_dump`` (custom format) / ``pg_restore``, if installed.
Uploaded report files (``data_dir/rapports``) are not included: copy that folder separately.
"""

from __future__ import annotations

import argparse
import os
import shutil
import sqlite3
import subprocess
from datetime import datetime, timedelta
from pathlib import Path

from sqlalchemy import delete, func, select
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

from diagbase import models as m
from diagbase.config import get_settings

# Journal events that must survive any purge: the forced type of a reclassification is read
# from them (pipeline/reclassement.py), and merge undo traces are kept as audit.
# The ``fusions`` table itself is never touched by the purge.
PROTECTED_EVENTS = ("reclassement", "annulation_fusion")


class SauvegardeError(RuntimeError):
    """Backup or restore impossible (clear message, shown as is)."""


def _sqlite_path(url: str) -> Path:
    db = make_url(url).database
    if not db or db == ":memory:":
        raise SauvegardeError("base SQLite en mémoire : rien à sauvegarder")
    return Path(db)


def _tool(name: str) -> str:
    path = shutil.which(name)
    if path is None:
        raise SauvegardeError(
            f"« {name} » est introuvable : installez les outils clients PostgreSQL "
            "(paquet postgresql-client) puis recommencez."
        )
    return path


def _connexion_pg(url: str) -> tuple[str, dict[str, str]]:
    """Address without its password, and the environment that carries it (``PGPASSWORD``): the
    command line of a process can be read by every user of the machine."""
    adresse = make_url(url).set(drivername="postgresql")
    environnement = dict(os.environ)
    if adresse.password:
        environnement["PGPASSWORD"] = str(adresse.password)
    sans_mdp = adresse._replace(password=None)
    return sans_mdp.render_as_string(hide_password=False), environnement


def sauvegarder(url: str, dossier: Path, now: datetime | None = None) -> Path:
    """Write a backup of the database in ``dossier`` and return its path."""
    dossier.mkdir(parents=True, exist_ok=True)
    stamp = (now or m.utcnow()).strftime("%Y%m%d-%H%M%S")
    if url.startswith("sqlite"):
        source = _sqlite_path(url)
        if not source.exists():
            raise SauvegardeError(f"base introuvable : {source}")
        cible = dossier / f"diagbase-{stamp}.sqlite"
        src = sqlite3.connect(source)
        dst = sqlite3.connect(cible)
        try:
            src.backup(dst)  # consistent snapshot, even with concurrent writers
        finally:
            dst.close()
            src.close()
        return cible
    if url.startswith("postgresql"):
        cible = dossier / f"diagbase-{stamp}.dump"
        pg_url, environnement = _connexion_pg(url)
        res = subprocess.run(
            [_tool("pg_dump"), "--format=custom", f"--file={cible}", "--dbname", pg_url],
            capture_output=True,
            text=True,
            env=environnement,
        )
        if res.returncode != 0:
            cible.unlink(missing_ok=True)
            raise SauvegardeError(f"pg_dump a échoué : {res.stderr.strip()}")
        return cible
    raise SauvegardeError("type de base non pris en charge")


def restaurer(url: str, fichier: Path) -> None:
    """Replace the database content by the backup ``fichier``. Stop the app first."""
    if not fichier.exists():
        raise SauvegardeError(f"sauvegarde introuvable : {fichier}")
    if url.startswith("sqlite"):
        cible = _sqlite_path(url)
        try:
            check = sqlite3.connect(f"file:{fichier}?mode=ro", uri=True)
            ok = check.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
            check.close()
        except sqlite3.DatabaseError:
            ok = False
        if not ok:
            raise SauvegardeError(f"{fichier} n'est pas une sauvegarde SQLite valide")
        cible.parent.mkdir(parents=True, exist_ok=True)
        # Copy through the backup API too: replaces the content cleanly, WAL files included.
        src = sqlite3.connect(fichier)
        dst = sqlite3.connect(cible)
        try:
            src.backup(dst)
        finally:
            dst.close()
            src.close()
        return
    if url.startswith("postgresql"):
        pg_url, environnement = _connexion_pg(url)
        res = subprocess.run(
            [
                _tool("pg_restore"),
                "--clean",
                "--if-exists",
                "--no-owner",
                "--dbname",
                pg_url,
                str(fichier),
            ],
            capture_output=True,
            text=True,
            env=environnement,
        )
        if res.returncode != 0:
            raise SauvegardeError(f"pg_restore a échoué : {res.stderr.strip()}")
        return
    raise SauvegardeError("type de base non pris en charge")


def purger_journal(
    session: Session, jours: int, now: datetime | None = None, simulation: bool = False
) -> int:
    """Delete journal entries older than ``jours`` days, except the protected events.

    Returns the number of entries deleted (or that would be, if ``simulation``).
    ``jours`` <= 0 means purge disabled: nothing is deleted. The caller commits.
    """
    if jours <= 0:
        return 0
    limite = (now or m.utcnow()) - timedelta(days=jours)
    cond = (m.Journal.horodatage < limite, m.Journal.evenement.not_in(PROTECTED_EVENTS))
    if simulation:
        return session.scalar(select(func.count()).select_from(m.Journal).where(*cond)) or 0
    result = session.execute(delete(m.Journal).where(*cond))
    return int(result.rowcount or 0)  # type: ignore[attr-defined]


def run_cli(args: argparse.Namespace) -> int:
    """Entry point for the three commands; returns the exit code."""
    from diagbase.db import session_scope

    settings = get_settings()
    try:
        if args.cmd == "sauvegarde":
            dossier = args.dossier or settings.data_dir / "sauvegardes"
            print(f"Sauvegarde écrite : {sauvegarder(settings.database_url, dossier)}")
        elif args.cmd == "restauration":
            if not args.oui:
                print(
                    "La restauration remplace la base actuelle. Arrêtez l'application, puis "
                    "relancez avec --oui pour confirmer."
                )
                return 2
            restaurer(settings.database_url, args.fichier)
            print("Base restaurée.")
        else:
            jours = settings.journal_retention_days if args.jours is None else args.jours
            if jours <= 0:
                print(
                    "Purge désactivée : aucune durée choisie (--jours N ou "
                    "DIAGBASE_JOURNAL_RETENTION_DAYS)."
                )
                return 0
            with session_scope() as s:
                n = purger_journal(s, jours, simulation=args.simulation)
            verbe = "seraient supprimées" if args.simulation else "supprimées"
            print(f"{n} entrées du journal {verbe} (plus de {jours} jours).")
    except SauvegardeError as exc:
        print(f"Erreur : {exc}")
        return 1
    return 0
