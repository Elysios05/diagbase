"""Server-side SQL guard for natural-language and expert queries (SPEC §7).

Every query, whatever produced it (AI, rule-based mock, expert filter builder), goes through
:func:`check_sql` before execution. The guard parses the SQL with sqlglot and only accepts a
single read-only ``SELECT`` (or a set operation of SELECTs) that reads the authorised view
``v_diagnostics_complets`` and nothing else. A ``LIMIT`` is always enforced. Every refusal
carries a French explanation that is shown to the user and logged.

The guard is a defence layer, not the only one: execution also happens through a read-only
connection (PostgreSQL role ``diagbase_lecture`` with ``statement_timeout``; SQLite file opened
with ``mode=ro``).
"""

from __future__ import annotations

import contextlib
from dataclasses import dataclass
from typing import Any

import sqlglot
from sqlglot import exp
from sqlglot.errors import ParseError, SqlglotError, TokenError
from sqlglot.optimizer.scope import traverse_scope
from sqlglot.tokens import TokenType

from diagbase.views import VIEW_NAME

ALLOWED_TABLE = VIEW_NAME

# Functions refused outright (lower-case names).
FORBIDDEN_FUNCTIONS: frozenset[str] = frozenset(
    {
        "pg_sleep",
        "pg_read_file",
        "pg_read_binary_file",
        "pg_ls_dir",
        "pg_stat_file",
        "pg_terminate_backend",
        "pg_cancel_backend",
        "pg_reload_conf",
        "lo_import",
        "lo_export",
        "set_config",
        "current_setting",
        "load_extension",
        "readfile",
        "writefile",
        "edit",
        "fts3_tokenizer",
        "pragma",
        "query_to_xml",
        "query_to_xml_and_xmlschema",
        "table_to_xml",
        "table_to_xml_and_xmlschema",
        "cursor_to_xml",
        "database_to_xml",
        "schema_to_xml",
        "nextval",
        "setval",
        "currval",
        "lastval",
        "txid_current",
        "copy",
        "readcsv",
        "read_csv",
        "read_parquet",
        "read_json",
        "randomblob",
        "zeroblob",
        "sleep",
        "benchmark",
        "version",
        "currentversion",
        "sqlite_version",
        # Can fill the memory of the server with one short query.
        "repeat",
        "lpad",
        "rpad",
        "pad",
        "space",
        "format",
        "printf",
        "generate_series",
        "generateseries",
        "explodinggenerateseries",
        # Say something about the server or the account.
        "currentuser",
        "current_user",
        "sessionuser",
        "session_user",
        "currentschema",
        "current_schema",
        "currentdatabase",
        "current_database",
        "currentrole",
        "current_role",
        "currentcatalog",
        "current_catalog",
    }
)
# Functions that sqlglot does not know by itself are only accepted when listed here (the known
# ones are standard SQL: aggregates, text, dates, numbers).
ALLOWED_UNKNOWN_FUNCTIONS: frozenset[str] = frozenset(
    {
        "age",
        "btrim",
        "char_length",
        "date_part",
        "instr",
        "isfinite",
        "julianday",
        "make_date",
        "median",
        "num_nonnulls",
        "num_nulls",
        "strpos",
        "to_number",
        "total",
        "typeof",
        "unaccent",
        "unixepoch",
    }
)
# Any function whose name starts with one of these prefixes is refused.
FORBIDDEN_FUNCTION_PREFIXES: tuple[str, ...] = ("pg_", "dblink", "lo_", "sqlite_", "xp_")

# Identifiers that denote system catalogues / schemas.
FORBIDDEN_IDENTIFIERS: frozenset[str] = frozenset(
    {"information_schema", "sqlite_master", "sqlite_schema", "sqlite_temp_master", "pg_catalog"}
)
FORBIDDEN_IDENTIFIER_PREFIXES: tuple[str, ...] = ("pg_", "sqlite_")


def _optional(*names: str) -> tuple[type[exp.Expression], ...]:
    return tuple(getattr(exp, n) for n in names if hasattr(exp, n))


# Expression types that must never appear anywhere in the tree, with a French label.
FORBIDDEN_NODES: dict[type[exp.Expression], str] = {
    cls: label
    for cls, label in [
        *[(c, "INSERT") for c in _optional("Insert")],
        *[(c, "UPDATE") for c in _optional("Update")],
        *[(c, "DELETE") for c in _optional("Delete")],
        *[(c, "MERGE") for c in _optional("Merge")],
        *[(c, "CREATE") for c in _optional("Create")],
        *[(c, "DROP") for c in _optional("Drop")],
        *[(c, "ALTER") for c in _optional("Alter")],
        *[(c, "TRUNCATE") for c in _optional("TruncateTable")],
        *[(c, "PRAGMA") for c in _optional("Pragma")],
        *[(c, "SET") for c in _optional("Set")],
        *[(c, "COPY") for c in _optional("Copy")],
        *[(c, "ATTACH") for c in _optional("Attach")],
        *[(c, "DETACH") for c in _optional("Detach")],
        *[(c, "LOAD") for c in _optional("LoadData")],
        *[(c, "USE") for c in _optional("Use")],
        *[(c, "GRANT") for c in _optional("Grant")],
        *[(c, "REVOKE") for c in _optional("Revoke")],
        *[(c, "BEGIN") for c in _optional("Transaction")],
        *[(c, "COMMIT") for c in _optional("Commit")],
        *[(c, "ROLLBACK") for c in _optional("Rollback")],
        *[(c, "ANALYZE") for c in _optional("Analyze")],
        *[(c, "DESCRIBE") for c in _optional("Describe")],
        *[(c, "SHOW") for c in _optional("Show")],
        *[(c, "KILL") for c in _optional("Kill")],
        *[(c, "EXECUTE") for c in _optional("Execute")],
        *[(c, "DECLARE") for c in _optional("Declare")],
        *[(c, "CACHE") for c in _optional("Cache", "Uncache")],
        *[(c, "REFRESH") for c in _optional("Refresh")],
        *[(c, "COMMENT") for c in _optional("Comment")],
        *[(c, "EXPORT") for c in _optional("Export")],
    ]
}


@dataclass(frozen=True)
class GuardResult:
    """Outcome of :func:`check_sql`.

    ``sql`` is the rewritten, safe query (LIMIT enforced) when ``ok``; otherwise the input.
    ``motif`` explains a refusal in French. ``limite`` is the effective LIMIT.
    """

    ok: bool
    sql: str
    motif: str | None = None
    limite: int | None = None


class _Refus(Exception):
    def __init__(self, motif: str) -> None:
        super().__init__(motif)
        self.motif = motif


def normalize_dialect(dialect: str) -> str:
    d = (dialect or "").lower()
    if d in {"postgres", "postgresql", "psycopg", "pg"}:
        return "postgres"
    if d == "sqlite":
        return "sqlite"
    raise ValueError(f"Dialecte SQL non pris en charge : {dialect!r}")


def check_sql(sql: str, dialect: str, max_rows: int, view: str = ALLOWED_TABLE) -> GuardResult:
    """Validate ``sql`` and return a rewritten safe query, or a refusal with its reason.

    ``view`` is the only table the query may read: the view of the domain asked (one view
    per question; the real estate view by default).
    """
    try:
        d = normalize_dialect(dialect)
        if max_rows < 1:
            raise _Refus("Configuration invalide : la limite de lignes doit être positive.")
        tree = _parse_single(sql, d)
        limite = _enforce_limit(tree, max_rows)
        _check_tree(tree, view)
        out = tree.sql(dialect=d)
        # Defence in depth: the rewritten SQL must pass the same checks.
        again = _parse_single(out, d)
        _check_tree(again, view)
    except _Refus as refus:
        return GuardResult(ok=False, sql=sql, motif=refus.motif)
    return GuardResult(ok=True, sql=out, limite=limite)


# --------------------------------------------------------------------------------------
# Parsing


def _parse_single(sql: str, dialect: str) -> exp.Expression:
    if not sql or not sql.strip():
        raise _Refus("La requête est vide.")
    if "\x00" in sql:
        raise _Refus("La requête contient un caractère nul : refusée.")
    try:
        tokens = sqlglot.tokenize(sql, read=dialect)
    except (TokenError, SqlglotError) as e:
        raise _Refus(f"Requête SQL illisible : {_first_line(e)}") from e
    for i, tok in enumerate(tokens):
        if tok.comments:
            raise _Refus(
                "Les commentaires SQL (-- ou /* */) ne sont pas autorisés dans une requête."
            )
        if tok.token_type == TokenType.SEMICOLON and i != len(tokens) - 1:
            raise _Refus(
                "Une seule instruction SQL est autorisée : le point-virgule ne peut "
                "terminer que la requête."
            )
    try:
        statements = [s for s in sqlglot.parse(sql, read=dialect) if s is not None]
    except (ParseError, SqlglotError) as e:
        raise _Refus(f"Requête SQL invalide : {_first_line(e)}") from e
    if not statements:
        raise _Refus("La requête est vide.")
    if len(statements) > 1:  # pragma: no cover - caught by the semicolon check above
        raise _Refus("Une seule instruction SQL est autorisée.")
    tree = statements[0]
    while isinstance(tree, exp.Subquery) and not tree.alias:
        tree = tree.this
    if not isinstance(tree, exp.Select | exp.SetOperation):
        raise _Refus(f"Seules les requêtes SELECT sont autorisées : {_kind(tree)} refusé.")
    return tree


def _kind(node: Any) -> str:
    for cls, label in FORBIDDEN_NODES.items():
        if isinstance(node, cls):
            return label
    if isinstance(node, exp.Command):
        return str(node.this).upper()
    return type(node).__name__.upper()


def _first_line(e: Exception) -> str:
    msg = str(e).strip().splitlines()
    return msg[0] if msg else type(e).__name__


# --------------------------------------------------------------------------------------
# Tree checks


def _check_tree(tree: exp.Expression, view: str) -> None:
    cte_names = {cte.alias_or_name.lower() for cte in tree.find_all(exp.CTE)}
    for node in tree.walk():
        _check_node(node, cte_names, view)
    _check_scopes(tree, view)


def _check_node(node: Any, cte_names: set[str], view: str) -> None:
    for cls, label in FORBIDDEN_NODES.items():
        if isinstance(node, cls):
            raise _Refus(f"Seules les requêtes SELECT sont autorisées : {label} refusé.")
    if isinstance(node, exp.Command):
        raise _Refus(
            f"Seules les requêtes SELECT sont autorisées : {str(node.this).upper()} refusé."
        )
    if isinstance(node, exp.Into):
        raise _Refus("SELECT … INTO est interdit : aucune table ne peut être créée ou remplie.")
    if isinstance(node, exp.Lock):
        raise _Refus("Les verrous (FOR UPDATE / FOR SHARE) sont interdits en lecture seule.")
    if isinstance(node, exp.With) and node.args.get("recursive"):
        raise _Refus("Les requêtes récursives (WITH RECURSIVE) ne sont pas autorisées.")
    if isinstance(node, exp.Placeholder | exp.Parameter):
        raise _Refus("Les paramètres ($1, ?, :nom) ne sont pas autorisés : écrivez les valeurs.")
    if isinstance(node, exp.Identifier):
        _check_identifier(node.name)
    if isinstance(node, exp.Func):
        _check_function(node)
    if isinstance(node, exp.Anonymous):
        _check_unknown_function(node)
    if isinstance(node, exp.Table):
        _check_table(node, cte_names, view)


def _check_identifier(name: str) -> None:
    if name.startswith(("$", ":", "@", "?")):
        raise _Refus("Les paramètres ($1, ?, :nom) ne sont pas autorisés : écrivez les valeurs.")
    low = name.lower()
    if low in FORBIDDEN_IDENTIFIERS or low.startswith(FORBIDDEN_IDENTIFIER_PREFIXES):
        raise _Refus(
            f"Accès aux objets système interdit : « {name} » (catalogues pg_catalog, "
            "information_schema, sqlite_master…)."
        )


def _function_names(node: exp.Func) -> set[str]:
    names = {type(node).key.lower()}
    if isinstance(node, exp.Anonymous):
        names.add(str(node.name).lower())
    else:
        with contextlib.suppress(Exception):
            names.add(node.sql_name().lower())
    return names


def _check_function(node: exp.Func) -> None:
    for name in _function_names(node):
        if name in FORBIDDEN_FUNCTIONS or name.startswith(FORBIDDEN_FUNCTION_PREFIXES):
            shown = node.name if isinstance(node, exp.Anonymous) else name
            raise _Refus(f"Fonction interdite : {shown}() n'est pas autorisée dans une requête.")


def _check_unknown_function(node: exp.Anonymous) -> None:
    if str(node.name).lower() not in ALLOWED_UNKNOWN_FUNCTIONS:
        raise _Refus(f"Fonction non autorisée : {node.name}().")


def _check_table(node: exp.Table, cte_names: set[str], view: str) -> None:
    if not isinstance(node.this, exp.Identifier):
        raise _Refus(
            "Source de données non autorisée : seule la vue "
            f"{view} peut être interrogée (pas de fonction dans FROM)."
        )
    if node.args.get("db") or node.args.get("catalog"):
        raise _Refus(
            f"Les noms qualifiés par un schéma sont interdits : « {node.sql()} ». "
            f"Utilisez simplement {view}."
        )
    name = node.name.lower()
    if name != view.lower() and name not in cte_names:
        raise _Refus(_table_refusal(node.name, view))


def _table_refusal(name: str, view: str) -> str:
    return f"Table non autorisée : « {name} ». Seule la vue {view} peut être interrogée."


def _check_scopes(tree: exp.Expression, view: str) -> None:
    """Resolve each FROM/JOIN source in its scope: a real table must be the view.

    This catches CTE-name shadowing tricks where a name defined in an inner scope is reused
    in an outer one to reach a real table.
    """
    try:
        scopes = traverse_scope(tree)
    except Exception as e:  # pragma: no cover - sqlglot internal failure
        raise _Refus(f"Structure de requête non analysable : {_first_line(e)}") from e
    for scope in scopes:
        for source in scope.sources.values():
            if isinstance(source, exp.Table) and source.name.lower() != view.lower():
                raise _Refus(_table_refusal(source.name, view))


# --------------------------------------------------------------------------------------
# LIMIT


def _enforce_limit(tree: exp.Expression, max_rows: int) -> int:
    current = tree.args.get("limit")
    value: int | None = None
    if isinstance(current, exp.Fetch):
        count = current.args.get("count")
        value = _int_literal(count)
    elif isinstance(current, exp.Limit):
        value = _int_literal(current.expression)
    effective = max_rows if value is None or value > max_rows or value < 0 else value
    tree.set("limit", exp.Limit(expression=exp.Literal.number(effective)))
    return effective


def _int_literal(node: exp.Expression | None) -> int | None:
    if isinstance(node, exp.Literal) and not node.is_string:
        try:
            return int(str(node.this))
        except ValueError:
            return None
    return None
