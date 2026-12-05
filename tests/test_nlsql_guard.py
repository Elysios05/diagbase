"""SQL guard (SPEC §7): SELECT only, on the authorised view only, LIMIT enforced."""

from __future__ import annotations

import pytest

from diagbase.nlsql.guard import GuardResult, check_sql, normalize_dialect

V = "v_diagnostics_complets"
DIALECTS = ["postgres", "sqlite"]


def ok(sql: str, dialect: str = "postgres", max_rows: int = 500) -> GuardResult:
    res = check_sql(sql, dialect, max_rows)
    assert res.ok, res.motif
    return res


def refus(sql: str, dialect: str = "postgres", max_rows: int = 500) -> str:
    res = check_sql(sql, dialect, max_rows)
    assert not res.ok, res.sql
    assert res.motif
    assert res.sql == sql  # the original is returned untouched
    return res.motif


# --------------------------------------------------------------------------------------
# Accepted queries


@pytest.mark.parametrize("dialect", DIALECTS)
@pytest.mark.parametrize(
    "sql",
    [
        f"SELECT * FROM {V}",
        f"select ville, count(*) as n from {V} group by ville order by n desc",
        f"SELECT * FROM {V} WHERE classe IN ('F', 'G') AND est_valide = TRUE",
        f"SELECT * FROM {V} WHERE expire_dans_jours BETWEEN 0 AND 90",
        f'SELECT "ville" FROM "{V}"',
        f"SELECT v.ville FROM {V} AS v JOIN {V} AS w ON v.bien_id = w.bien_id",
        f"SELECT ville FROM {V} UNION SELECT code_postal FROM {V}",
        f"SELECT ville FROM {V} UNION ALL SELECT ville FROM {V} WHERE classe = 'G'",
        f"SELECT ville FROM {V} INTERSECT SELECT ville FROM {V}",
        f"WITH x AS (SELECT * FROM {V} WHERE classe = 'G') SELECT ville FROM x",
        f"WITH x AS (SELECT * FROM {V}), y AS (SELECT * FROM x) SELECT * FROM y",
        f"SELECT * FROM {V} WHERE bien_id IN (SELECT bien_id FROM {V} WHERE classe = 'F')",
        f"SELECT * FROM (SELECT ville FROM {V}) AS sous",
        f"SELECT * FROM {V} WHERE adresse LIKE '%; DROP TABLE rapports --%'",
        f"SELECT * FROM {V} WHERE synthese = 'a /* b */ c'",
        f"SELECT * FROM {V};",
        f"(SELECT ville FROM {V})",
        f"SELECT COUNT(*) FROM {V} WHERE LOWER(ville) = 'valbrune'",
        f"SELECT * FROM {V} ORDER BY date_visite DESC LIMIT 10 OFFSET 5",
        f"SELECT CASE WHEN classe = 'G' THEN 'passoire' ELSE 'ok' END FROM {V}",
        f"SELECT COALESCE(lot, '-'), ROUND(valeur, 1) FROM {V}",
        f"SELECT * FROM {V} WHERE EXISTS (SELECT 1 FROM {V} AS x WHERE x.classe = 'G')",
    ],
)
def test_accepted(sql, dialect):
    res = ok(sql, dialect)
    assert "LIMIT" in res.sql.upper()
    assert res.motif is None


@pytest.mark.parametrize("dialect", DIALECTS)
def test_limit_added(dialect):
    res = ok(f"SELECT * FROM {V}", dialect, max_rows=200)
    assert res.sql == f"SELECT * FROM {V} LIMIT 200"
    assert res.limite == 200


@pytest.mark.parametrize("dialect", DIALECTS)
def test_limit_reduced(dialect):
    res = ok(f"SELECT * FROM {V} LIMIT 100000", dialect, max_rows=500)
    assert res.sql.endswith("LIMIT 500")
    assert res.limite == 500


def test_limit_kept_when_lower():
    res = ok(f"SELECT * FROM {V} LIMIT 10", max_rows=500)
    assert res.sql.endswith("LIMIT 10")
    assert res.limite == 10


def test_limit_non_literal_replaced():
    assert ok(f"SELECT * FROM {V} LIMIT ALL").sql.endswith("LIMIT 500")
    assert ok(f"SELECT * FROM {V} LIMIT 5 + 5").sql.endswith("LIMIT 500")


def test_limit_on_union_is_global():
    res = ok(f"SELECT ville FROM {V} UNION SELECT ville FROM {V}", max_rows=50)
    assert res.sql.endswith("LIMIT 50")
    assert res.sql.upper().count("LIMIT") == 1


def test_fetch_first_converted():
    res = ok(f"SELECT * FROM {V} FETCH FIRST 3 ROWS ONLY")
    assert res.sql.endswith("LIMIT 3")
    assert "FETCH" not in res.sql


def test_cte_with_limit():
    res = ok(f"WITH x AS (SELECT * FROM {V}) SELECT * FROM x LIMIT 5")
    assert res.sql == f"WITH x AS (SELECT * FROM {V}) SELECT * FROM x LIMIT 5"


def test_case_insensitive_view_name():
    ok("SELECT * FROM V_DIAGNOSTICS_COMPLETS")


def test_trailing_semicolon_dropped():
    assert ";" not in ok(f"SELECT * FROM {V} ;").sql


# --------------------------------------------------------------------------------------
# Refusals


@pytest.mark.parametrize("dialect", DIALECTS)
@pytest.mark.parametrize(
    ("sql", "attendu"),
    [
        ("DELETE FROM rapports", "Seules les requêtes SELECT sont autorisées : DELETE refusé"),
        ("delete from rapports where 1=1", "DELETE refusé"),
        ("UPDATE rapports SET statut = 'X'", "UPDATE refusé"),
        ("INSERT INTO utilisateurs (login) VALUES ('pirate')", "INSERT refusé"),
        ("DROP TABLE rapports", "DROP refusé"),
        ("DROP VIEW v_diagnostics_complets", "DROP refusé"),
        ("CREATE TABLE x (a int)", "CREATE refusé"),
        ("ALTER TABLE rapports ADD COLUMN x int", "ALTER refusé"),
        ("TRUNCATE rapports", "refusé"),
        ("GRANT ALL ON rapports TO public", "refusé"),
        ("VACUUM", "VACUUM refusé"),
        ("PRAGMA table_info(rapports)", "PRAGMA refusé"),
        ("SET statement_timeout = 0", "SET refusé"),
        ("BEGIN", "refusé"),
        ("COMMIT", "refusé"),
        ("EXPLAIN SELECT * FROM v_diagnostics_complets", "refusé"),
        ("COPY rapports TO '/tmp/x.csv'", "refusé"),
        ("SHOW ALL", "refusé"),
        ("VALUES (1)", "refusé"),
    ],
)
def test_not_a_select(sql, attendu, dialect):
    assert attendu in refus(sql, dialect)


@pytest.mark.parametrize("dialect", DIALECTS)
def test_attach_refused(dialect):
    motif = refus("ATTACH DATABASE '/tmp/pirate.db' AS p", dialect)
    assert "refusé" in motif or "invalide" in motif


@pytest.mark.parametrize("dialect", DIALECTS)
@pytest.mark.parametrize(
    "sql",
    [
        f"SELECT * FROM {V}; DROP TABLE rapports",
        f"SELECT * FROM {V}; DROP TABLE rapports;",
        f"SELECT * FROM {V};SELECT * FROM {V}",
        f"SELECT * FROM {V} WHERE ville = 'x'; DELETE FROM alias",
        ";;",
    ],
)
def test_multiple_statements(sql, dialect):
    motif = refus(sql, dialect)
    assert "Une seule instruction" in motif or "vide" in motif


@pytest.mark.parametrize("dialect", DIALECTS)
@pytest.mark.parametrize(
    "sql",
    [
        f"SELECT * FROM {V} -- commentaire",
        f"SELECT * FROM {V} WHERE ville = 'x' --' AND 1=0",
        f"SELECT * FROM {V} /* commentaire */",
        f"SELECT /* x */ * FROM {V}",
        f"SELECT * FROM {V} WHERE 1=1 /*! DROP */",
    ],
)
def test_comments_refused(sql, dialect):
    assert "commentaires" in refus(sql, dialect)


@pytest.mark.parametrize("dialect", DIALECTS)
@pytest.mark.parametrize(
    ("sql", "table"),
    [
        ("SELECT * FROM rapports", "rapports"),
        ('SELECT * FROM "rapports"', "rapports"),
        ("SELECT * FROM RAPPORTS", "RAPPORTS"),
        ("SELECT * FROM utilisateurs", "utilisateurs"),
        (f"SELECT ville FROM {V} UNION SELECT login FROM utilisateurs", "utilisateurs"),
        (f"SELECT * FROM {V} UNION SELECT * FROM utilisateurs", "utilisateurs"),
        (f"SELECT * FROM {V} WHERE rapport_id IN (SELECT id FROM rapports)", "rapports"),
        (f"SELECT *, (SELECT texte_pdf FROM rapports LIMIT 1) FROM {V}", "rapports"),
        (f"SELECT * FROM {V} WHERE EXISTS (SELECT 1 FROM alias)", "alias"),
        (f"SELECT * FROM {V} v JOIN diagnostics d ON d.id = v.diagnostic_id", "diagnostics"),
        (f"SELECT * FROM {V}, journal", "journal"),
        ("WITH x AS (SELECT * FROM alias) SELECT * FROM x", "alias"),
        (f"WITH x AS (SELECT * FROM {V} UNION SELECT * FROM alias) SELECT * FROM x", "alias"),
        (f"SELECT * FROM (SELECT * FROM utilisateurs) AS {V}", "utilisateurs"),
        (
            f"SELECT * FROM (WITH rapports AS (SELECT * FROM {V}) SELECT * FROM rapports) a, "
            "rapports",
            "rapports",
        ),
        ("SELECT * FROM v_diagnostics_complets_bis", "v_diagnostics_complets_bis"),
        ("SELECT 1 FROM parametres", "parametres"),
    ],
)
def test_other_tables_refused(sql, table, dialect):
    motif = refus(sql, dialect)
    assert "Table non autorisée" in motif
    assert table in motif
    assert V in motif


@pytest.mark.parametrize("dialect", DIALECTS)
@pytest.mark.parametrize(
    "sql",
    [
        "SELECT * FROM pg_catalog.pg_tables",
        "SELECT * FROM information_schema.tables",
        f"SELECT * FROM public.{V}",
        f"SELECT * FROM main.{V}",
        "SELECT * FROM sqlite_master",
        "SELECT * FROM sqlite_schema",
        "SELECT * FROM pg_user",
        "SELECT * FROM pg_shadow",
        f"SELECT pg_catalog.lower(ville) FROM {V}",
        'SELECT * FROM "pg_catalog"."pg_roles"',
    ],
)
def test_system_objects_refused(sql, dialect):
    motif = refus(sql, dialect)
    assert any(k in motif for k in ("schéma", "système", "Table non autorisée")), motif


@pytest.mark.parametrize("dialect", DIALECTS)
@pytest.mark.parametrize(
    ("sql", "fonction"),
    [
        ("SELECT pg_sleep(10)", "pg_sleep"),
        (f"SELECT PG_SLEEP(10) FROM {V}", "pg_sleep"),
        (f"SELECT Pg_Sleep(10) FROM {V}", "pg_sleep"),
        (f"SELECT * FROM {V} WHERE 1 = (SELECT 1 FROM {V} WHERE pg_sleep(5) IS NULL)", "pg_sleep"),
        (f"SELECT pg_catalog.pg_sleep(1) FROM {V}", "pg_"),
        (f"SELECT pg_read_file('/etc/passwd') FROM {V}", "pg_read_file"),
        (f"SELECT pg_read_binary_file('/etc/passwd') FROM {V}", "pg_read_binary_file"),
        ("SELECT * FROM pg_ls_dir('.')", "pg_ls_dir"),
        (f"SELECT lo_import('/etc/passwd') FROM {V}", "lo_import"),
        (f"SELECT lo_export(1, '/tmp/x') FROM {V}", "lo_export"),
        (f"SELECT dblink('host=x', 'select 1') FROM {V}", "dblink"),
        (f"SELECT dblink_exec('host=x', 'drop table rapports') FROM {V}", "dblink_exec"),
        (f"SELECT set_config('statement_timeout', '0', false) FROM {V}", "set_config"),
        (f"SELECT current_setting('data_directory') FROM {V}", "current_setting"),
        (f"SELECT pg_terminate_backend(1) FROM {V}", "pg_terminate_backend"),
        (f"SELECT pg_cancel_backend(1) FROM {V}", "pg_cancel_backend"),
        (f"SELECT load_extension('x') FROM {V}", "load_extension"),
        (f"SELECT readfile('/etc/passwd') FROM {V}", "readfile"),
        (f"SELECT writefile('/tmp/x', 'y') FROM {V}", "writefile"),
        (f"SELECT sqlite_version() FROM {V}", "version"),
        (f"SELECT query_to_xml('select * from rapports', true, true, '') FROM {V}", "query_to"),
        (f"SELECT nextval('rapports_id_seq') FROM {V}", "nextval"),
        (f"SELECT version() FROM {V}", "version"),
        (f"SELECT randomblob(1000000000) FROM {V}", "randomblob"),
    ],
)
def test_dangerous_functions(sql, fonction, dialect):
    motif = refus(sql, dialect)
    assert "interdit" in motif or "Source de données non autorisée" in motif, motif
    assert fonction.lower() in motif.lower() or "système" in motif or "FROM" in motif


@pytest.mark.parametrize("dialect", DIALECTS)
@pytest.mark.parametrize(
    "sql",
    [
        "WITH x AS (DELETE FROM rapports RETURNING *) SELECT * FROM x",
        "WITH x AS (UPDATE rapports SET statut = 'X' RETURNING id) SELECT * FROM x",
        "WITH x AS (INSERT INTO alias (champ) VALUES ('a') RETURNING id) SELECT * FROM x",
        f"with X as (delete from rapports returning *) select * from {V}",
    ],
)
def test_data_modifying_cte(sql, dialect):
    motif = refus(sql, dialect)
    assert "Seules les requêtes SELECT sont autorisées" in motif


@pytest.mark.parametrize("dialect", DIALECTS)
def test_select_into_refused(dialect):
    assert "INTO" in refus(f"SELECT * INTO copie FROM {V}", dialect)


@pytest.mark.parametrize("dialect", DIALECTS)
@pytest.mark.parametrize("lock", ["FOR UPDATE", "FOR SHARE", "FOR NO KEY UPDATE"])
def test_locks_refused(dialect, lock):
    motif = refus(f"SELECT * FROM {V} {lock}", dialect)
    assert "verrous" in motif or "invalide" in motif


@pytest.mark.parametrize("dialect", DIALECTS)
@pytest.mark.parametrize("param", ["$1", "?", ":ville"])
def test_parameters_refused(dialect, param):
    motif = refus(f"SELECT * FROM {V} WHERE ville = {param}", dialect)
    assert "paramètres" in motif or "invalide" in motif


@pytest.mark.parametrize("dialect", DIALECTS)
def test_function_in_from_refused(dialect):
    assert "Source de données" in refus("SELECT * FROM generate_series(1, 10)", dialect)


@pytest.mark.parametrize(
    "sql", ["", "   ", "SELEC * FROM x", f"SELECT * FROM {V} WHERE", "SELECT 'abc", "\x00"]
)
def test_invalid_sql(sql):
    motif = refus(sql)
    assert any(k in motif for k in ("vide", "invalide", "illisible", "nul")), motif


def test_identifier_with_system_prefix_refused():
    assert "système" in refus(f"SELECT ville AS pg_x FROM {V}")


def test_rewritten_sql_revalidated(monkeypatch):
    """If generation produced something unsafe, the second pass must refuse it."""
    from sqlglot import exp

    from diagbase.nlsql import guard

    original = guard._parse_single
    calls = {"n": 0}

    def fake(sql, dialect):
        calls["n"] += 1
        if calls["n"] == 2:
            return exp.select("*").from_("rapports")
        return original(sql, dialect)

    monkeypatch.setattr(guard, "_parse_single", fake)
    assert "rapports" in (check_sql(f"SELECT * FROM {V}", "postgres", 10).motif or "")


def test_dialects():
    assert normalize_dialect("postgresql") == "postgres"
    assert normalize_dialect("PostgreSQL") == "postgres"
    assert normalize_dialect("sqlite") == "sqlite"
    with pytest.raises(ValueError):
        normalize_dialect("oracle")
    with pytest.raises(ValueError):
        check_sql(f"SELECT * FROM {V}", "oracle", 10)


def test_invalid_max_rows():
    assert "limite" in refus(f"SELECT * FROM {V}", max_rows=0)


def test_motif_shown_for_command_keyword():
    assert "VACUUM refusé" in refus("VACUUM rapports")
