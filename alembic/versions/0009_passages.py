"""passages des rapports et index plein texte (issue #130)

Revision ID: 0009
Revises: 0008
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

from diagbase.views import create_fulltext, drop_fulltext

revision: str = "0009"
down_revision: str | None = "0008"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# Same type as ``models.JsonType``: JSON, stored as JSONB on PostgreSQL.
JSON_TYPE = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")


def upgrade() -> None:
    op.create_table(
        "passages",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("rapport_id", sa.Integer(), nullable=False),
        sa.Column("page", sa.Integer(), nullable=False),
        sa.Column("rang", sa.Integer(), nullable=False),
        sa.Column("texte", sa.Text(), nullable=False),
        sa.Column("zones", JSON_TYPE, nullable=True),
        sa.ForeignKeyConstraint(
            ["rapport_id"],
            ["rapports.id"],
            name="fk_passages_rapport_id_rapports",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_passages"),
    )
    op.create_index("ix_passages_rapport_id", "passages", ["rapport_id"])
    # Generated tsvector column + GIN index (PostgreSQL) or FTS5 table + triggers (SQLite).
    # The read-only role is not granted anything: it keeps seeing only the view.
    create_fulltext(op.get_bind())


def downgrade() -> None:
    drop_fulltext(op.get_bind())
    op.drop_index("ix_passages_rapport_id", table_name="passages")
    op.drop_table("passages")
