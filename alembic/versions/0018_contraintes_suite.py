"""contraintes de cohérence, suite : score et archétype ; index redondant retiré (issue #212)

Revision ID: 0018
Revises: 0017

Two CHECK constraints left out of 0017 until the tests that wrote out-of-rule values were fixed
(decision of the project lead on #132): the report's quality score between 0 and 100 (the
quality engine clamps it) and the diagnostic's archetype among the archetypes (copied from its
type at filing). ``ix_rapports_domaine`` (0011) is dropped: ``ix_rapports_domaine_maj_le`` and
``ix_rapports_domaine_statut`` (0017) start with the same column, and the measurements on
PostgreSQL 16 show no query slower without it (docs/choix-techniques.md).

Same SQLite handling as 0017: foreign keys off while ``batch_alter_table`` rebuilds ``rapports``
and ``diagnostics``, every view dropped first and recreated after (unchanged).
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from diagbase.domaines.baux import vue as vue_baux
from diagbase.domaines.controle_technique import vue as vue_controles
from diagbase.domaines.factures import vue as vue_factures
from diagbase.views import create_views, drop_views

revision: str = "0018"
down_revision: str | None = "0017"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# table -> [(constraint name, condition)], frozen at this revision.
CONSTRAINTS: dict[str, list[tuple[str, str]]] = {
    "rapports": [
        (
            "ck_rapports_score_qualite",
            "score_qualite IS NULL OR (score_qualite >= 0 AND score_qualite <= 100)",
        )
    ],
    "diagnostics": [
        ("ck_diagnostics_archetype", "archetype IN ('binaire', 'valeur', 'composite')")
    ],
}

# Rebuilt tables that other tables reference.
PARENTS = ("rapports", "diagnostics")

# Views at this revision, at the version they have here (frozen): real estate v3, showcases v1.
SHOWCASE_VIEWS = [
    (vue_factures.VIEW_NAME, vue_factures.view_sql, 1),
    (vue_baux.VIEW_NAME, vue_baux.view_sql, 1),
    (vue_controles.VIEW_NAME, vue_controles.view_sql, 1),
]


def upgrade() -> None:
    conn = op.get_bind()
    _before_rebuild(conn)
    for table, constraints in CONSTRAINTS.items():
        with op.batch_alter_table(table) as batch:
            if table == "rapports":
                batch.drop_index("ix_rapports_domaine")
            for name, condition in constraints:
                batch.create_check_constraint(op.f(name), condition)
    _after_rebuild(conn)


def downgrade() -> None:
    conn = op.get_bind()
    _before_rebuild(conn)
    for table, constraints in reversed(CONSTRAINTS.items()):
        with op.batch_alter_table(table) as batch:
            for name, _condition in reversed(constraints):
                batch.drop_constraint(op.f(name), type_="check")
            if table == "rapports":
                batch.create_index("ix_rapports_domaine", ["domaine"])
    _after_rebuild(conn)


def _before_rebuild(conn: sa.Connection) -> None:
    if conn.dialect.name != "sqlite":
        return
    # Outside a write transaction only (SQLite ignores it inside one): checked just below.
    conn.exec_driver_sql("PRAGMA foreign_keys=OFF")
    if conn.exec_driver_sql("PRAGMA foreign_keys").scalar() and any(
        conn.execute(sa.text(f"SELECT 1 FROM {table} LIMIT 1")).first() for table in PARENTS
    ):
        raise RuntimeError(
            "migration 0018 sous SQLite : les clés étrangères n'ont pas pu être coupées "
            "(une transaction d'écriture est ouverte) ; relancez « alembic upgrade head » seul"
        )
    drop_views(conn)
    for name, _sql, _version in SHOWCASE_VIEWS:
        conn.execute(sa.text(f"DROP VIEW IF EXISTS {name}"))


def _after_rebuild(conn: sa.Connection) -> None:
    if conn.dialect.name != "sqlite":
        return
    create_views(conn, version=3)
    for _name, sql, version in SHOWCASE_VIEWS:
        conn.execute(sa.text(sql(conn.dialect.name, version)))
    conn.exec_driver_sql("PRAGMA foreign_keys=ON")
