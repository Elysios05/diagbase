"""Execution of guarded queries on a READ-ONLY connection (SPEC §7).

* PostgreSQL: connection with ``settings.readonly_database_url`` (role ``diagbase_lecture``,
  which can only SELECT the view), inside a ``READ ONLY`` transaction with
  ``SET LOCAL statement_timeout``. Without a read-only URL, execution is refused: there is no
  silent fallback to the main (read-write) account.
* SQLite: the database file is reopened with ``file:…?mode=ro`` and a progress handler
  interrupts queries that exceed the time budget.

The SQL must already have passed :func:`diagbase.nlsql.guard.check_sql`.
"""

from __future__ import annotations

import sqlite3
import time
from dataclasses import dataclass, field
from datetime import date, datetime
from datetime import time as dtime
from decimal import Decimal
from functools import lru_cache
from pathlib import Path
from typing import Any
from urllib.parse import quote

from sqlalchemy import Engine, create_engine, pool
from sqlalchemy.engine import make_url
from sqlalchemy.exc import DBAPIError, SQLAlchemyError

from diagbase.config import Settings

BOOLEAN_COLUMNS = frozenset({"est_valide", "resultat_binaire"})
PROGRESS_STEPS = 1000


class ExecutionError(Exception):
    """Query could not be run; the message is in French and safe to show."""


@dataclass
class Completude:
    nb_lignes_incompletes: int = 0
    colonnes_avec_vides: list[str] = field(default_factory=list)
    # Per column with at least one empty value: {"colonne", "nb_vides", "nb_lignes", "pourcentage"}.
    detail_colonnes: list[dict[str, Any]] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        return {
            "nb_lignes_incompletes": self.nb_lignes_incompletes,
            "colonnes_avec_vides": list(self.colonnes_avec_vides),
            "detail_colonnes": [dict(d) for d in self.detail_colonnes],
        }


@dataclass
class Resultat:
    colonnes: list[str]
    lignes: list[list[Any]]
    nb_lignes: int
    tronque: bool
    completude: Completude

    def as_dict(self) -> dict[str, Any]:
        return {
            "colonnes": self.colonnes,
            "lignes": self.lignes,
            "nb_lignes": self.nb_lignes,
            "tronque": self.tronque,
            "completude": self.completude.as_dict(),
        }


def run_query(
    sql: str,
    settings: Settings,
    engine: Engine,
    *,
    limite: int | None = None,
    allow_main_connection_for_tests: bool = False,
) -> Resultat:
    """Run a guarded SELECT read-only and return JSON-serialisable rows.

    ``limite`` is the LIMIT enforced by the guard (defaults to ``settings.sql_max_rows``);
    ``tronque`` is true when that many rows came back.
    """
    max_rows = limite or settings.sql_max_rows
    if engine.dialect.name == "postgresql":
        colonnes, rows = _run_postgres(
            sql, settings, engine, max_rows, allow_main_connection_for_tests
        )
    elif engine.dialect.name == "sqlite":
        colonnes, rows = _run_sqlite(sql, settings, engine, max_rows)
    else:
        raise ExecutionError(f"Moteur de base non pris en charge : {engine.dialect.name}.")
    lignes = [[_jsonable(colonnes[i], v) for i, v in enumerate(row)] for row in rows]
    return Resultat(
        colonnes=colonnes,
        lignes=lignes,
        nb_lignes=len(lignes),
        tronque=len(lignes) >= max_rows,
        completude=completude(colonnes, lignes),
    )


def completude(colonnes: list[str], lignes: list[list[Any]]) -> Completude:
    vides: set[int] = set()
    par_colonne: dict[int, int] = {}
    incompletes = 0
    for row in lignes:
        empty = [
            i for i, v in enumerate(row) if v is None or (isinstance(v, str) and not v.strip())
        ]
        if empty:
            incompletes += 1
            vides.update(empty)
            for i in empty:
                par_colonne[i] = par_colonne.get(i, 0) + 1
    total = len(lignes)
    detail = [
        {
            "colonne": colonnes[i],
            "nb_vides": par_colonne[i],
            "nb_lignes": total,
            "pourcentage": round(100 * par_colonne[i] / total, 1),
        }
        for i in sorted(par_colonne)
    ]
    return Completude(
        nb_lignes_incompletes=incompletes,
        colonnes_avec_vides=[c for i, c in enumerate(colonnes) if i in vides],
        detail_colonnes=detail,
    )


def _jsonable(column: str, value: Any) -> Any:
    if value is None or isinstance(value, str | bool):
        return value
    if column in BOOLEAN_COLUMNS and isinstance(value, int):
        return bool(value)
    if isinstance(value, int | float):
        return value
    if isinstance(value, Decimal):
        return int(value) if value == value.to_integral_value() else float(value)
    if isinstance(value, datetime | date | dtime):
        return value.isoformat()
    if isinstance(value, bytes | memoryview):
        return "<binaire>"
    return str(value)


def _timeout_message(settings: Settings) -> str:
    return (
        f"La requête a dépassé le délai maximal autorisé ({settings.sql_timeout_ms} ms) et a "
        "été interrompue. Ajoutez des filtres pour la rendre plus sélective."
    )


def _error_message(e: BaseException) -> str:
    orig = getattr(e, "orig", None) or e
    text = str(orig).strip().splitlines()
    detail = text[0] if text else type(orig).__name__
    low = detail.lower()
    if "read-only" in low or "readonly" in low or "read only" in low:
        return "Écriture interdite : les requêtes s'exécutent en lecture seule."
    if "permission denied" in low:
        return "Accès refusé par la base : le compte de lecture ne peut lire que la vue autorisée."
    return f"La requête SQL n'a pas pu être exécutée : {detail}"


# --------------------------------------------------------------------------------------
# PostgreSQL


@lru_cache(maxsize=8)
def _readonly_engine(url: str) -> Engine:
    # NullPool: no idle connection kept open with the read-only role.
    return create_engine(url, poolclass=pool.NullPool)


def _run_postgres(
    sql: str, settings: Settings, engine: Engine, max_rows: int, allow_main: bool
) -> tuple[list[str], list[tuple[Any, ...]]]:
    if settings.readonly_database_url:
        ro_engine = _readonly_engine(settings.readonly_database_url)
    elif allow_main:
        ro_engine = engine
    else:
        raise ExecutionError(
            "Exécution refusée : aucune connexion en lecture seule n'est configurée "
            "(DIAGBASE_READONLY_DATABASE_URL, rôle diagbase_lecture). Par sécurité, les "
            "requêtes ne sont jamais exécutées avec le compte principal."
        )
    timeout = max(1, int(settings.sql_timeout_ms))
    try:
        with ro_engine.connect() as conn:
            try:
                conn.exec_driver_sql("SET TRANSACTION READ ONLY")
                conn.exec_driver_sql(f"SET LOCAL statement_timeout = {timeout}")
                # Raw DBAPI cursor without parameters: '%' in LIKE patterns is not taken
                # for a placeholder.
                dbapi = conn.connection.dbapi_connection
                assert dbapi is not None
                cur = dbapi.cursor()
                try:
                    cur.execute(sql)
                    colonnes = [d[0] for d in cur.description or []]
                    rows = [tuple(r) for r in cur.fetchmany(max_rows)]
                finally:
                    cur.close()
            finally:
                conn.rollback()
    except DBAPIError as e:
        if _is_query_canceled(e.orig):
            raise ExecutionError(_timeout_message(settings)) from e
        raise ExecutionError(_error_message(e)) from e
    except SQLAlchemyError as e:
        raise ExecutionError(_error_message(e)) from e
    except Exception as e:  # psycopg errors raised by the raw cursor
        if _is_query_canceled(e):
            raise ExecutionError(_timeout_message(settings)) from e
        if type(e).__module__.startswith("psycopg"):
            raise ExecutionError(_error_message(e)) from e
        raise
    return colonnes, rows


def _is_query_canceled(orig: BaseException | None) -> bool:
    sqlstate = getattr(orig, "sqlstate", None) or getattr(orig, "pgcode", None)
    return sqlstate == "57014" or "statement timeout" in str(orig).lower()


# --------------------------------------------------------------------------------------
# SQLite


def sqlite_readonly_uri(database: str) -> str:
    path = Path(database).expanduser().resolve()
    return f"file:{quote(str(path))}?mode=ro"


def _sqlite_path(settings: Settings, engine: Engine) -> str:
    url = make_url(settings.readonly_database_url) if settings.readonly_database_url else engine.url
    database = url.database
    if not database or database == ":memory:" or database.startswith("file:"):
        raise ExecutionError(
            "Exécution refusée : une base SQLite en mémoire ne peut pas être rouverte en "
            "lecture seule."
        )
    return database


def _run_sqlite(
    sql: str, settings: Settings, engine: Engine, max_rows: int
) -> tuple[list[str], list[tuple[Any, ...]]]:
    database = _sqlite_path(settings, engine)
    if not Path(database).exists():
        raise ExecutionError("Base de données introuvable : exécution impossible.")
    deadline = time.monotonic() + max(1, settings.sql_timeout_ms) / 1000.0
    timed_out = False

    def progress() -> int:
        nonlocal timed_out
        if time.monotonic() > deadline:
            timed_out = True
            return 1
        return 0

    try:
        conn = sqlite3.connect(sqlite_readonly_uri(database), uri=True, timeout=5)
    except sqlite3.Error as e:
        raise ExecutionError(_error_message(e)) from e
    try:
        conn.execute("PRAGMA query_only = ON")
        conn.set_progress_handler(progress, PROGRESS_STEPS)
        cur = conn.execute(sql)
        colonnes = [d[0] for d in cur.description or []]
        rows = [tuple(r) for r in cur.fetchmany(max_rows)]
    except sqlite3.Error as e:
        if timed_out or "interrupted" in str(e).lower():
            raise ExecutionError(_timeout_message(settings)) from e
        raise ExecutionError(_error_message(e)) from e
    finally:
        conn.close()
    return colonnes, rows
