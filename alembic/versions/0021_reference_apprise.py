"""référence apprise par la revue : provenance des lignes des registres (issue #219)

Revision ID: 0021
Revises: 0020

Every reference registry (``ref_biens``, ``ref_diagnostiqueurs``, ``ref_fournisseurs``,
``ref_centres_controle``, ``ref_bailleurs``) gets four columns: ``provenance`` (``chargee`` for
a row of the CSV file, ``apprise`` for a row learnt from a document validated in review),
``appris_le``, ``appris_par`` and ``appris_rapport_id``. Existing rows come from the CSV files:
they get ``chargee`` from the server default. Plain ``ALTER TABLE ... ADD COLUMN`` in both
dialects (SQLite adds a column in place), so no table is rebuilt and the views are left alone.
Downgrade drops the four columns (the learnt rows are dropped first: without their provenance
they would pass for loaded ones).
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0021"
down_revision: str | None = "0020"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# Frozen at this revision.
TABLES = (
    "ref_biens",
    "ref_diagnostiqueurs",
    "ref_fournisseurs",
    "ref_centres_controle",
    "ref_bailleurs",
)
COLUMNS = ("appris_rapport_id", "appris_par", "appris_le", "provenance")


def upgrade() -> None:
    for table in TABLES:
        op.add_column(
            table,
            sa.Column(
                "provenance", sa.String(16), nullable=False, server_default="chargee"
            ),
        )
        op.add_column(table, sa.Column("appris_le", sa.DateTime(), nullable=True))
        op.add_column(table, sa.Column("appris_par", sa.String(80), nullable=True))
        op.add_column(table, sa.Column("appris_rapport_id", sa.Integer(), nullable=True))


def downgrade() -> None:
    for table in TABLES:
        op.execute(f"DELETE FROM {table} WHERE provenance = 'apprise'")
        for column in COLUMNS:
            op.drop_column(table, column)
