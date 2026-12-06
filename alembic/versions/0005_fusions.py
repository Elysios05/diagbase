"""fusions : historique des fusions d'entités, pour pouvoir les annuler

Revision ID: 0005
Revises: 0004
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0005"
down_revision: str | None = "0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# Same type as ``models.JsonType``: JSON, stored as JSONB on PostgreSQL.
JSON_TYPE = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")


def upgrade() -> None:
    op.create_table(
        "fusions",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("entite", sa.String(length=20), nullable=False),
        sa.Column("source_id", sa.Integer(), nullable=False),
        sa.Column("cible_id", sa.Integer(), nullable=False),
        sa.Column("acteur", sa.String(length=80), nullable=False),
        sa.Column("fusionne_le", sa.DateTime(), nullable=False),
        sa.Column("avant", JSON_TYPE, nullable=False),
        sa.Column("apres", JSON_TYPE, nullable=False),
        sa.Column("annulee_le", sa.DateTime(), nullable=True),
        sa.Column("annulee_par", sa.String(length=80), nullable=True),
        sa.PrimaryKeyConstraint("id", name="pk_fusions"),
    )
    op.create_index("ix_fusions_cible_id", "fusions", ["cible_id"])


def downgrade() -> None:
    op.drop_index("ix_fusions_cible_id", table_name="fusions")
    op.drop_table("fusions")
