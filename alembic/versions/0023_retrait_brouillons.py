"""retrait des brouillons de revue, jamais utilisés par l'interface

Revision ID: 0023
Revises: 0022

The table ``brouillons_revue`` (0005) was written by no route nor screen. The downgrade makes it
again, empty.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0023"
down_revision: str | None = "0022"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.drop_index("ix_brouillons_revue_rapport_id", table_name="brouillons_revue")
    op.drop_table("brouillons_revue")


def downgrade() -> None:
    op.create_table(
        "brouillons_revue",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("rapport_id", sa.Integer(), sa.ForeignKey("rapports.id"), nullable=False),
        sa.Column("relecteur", sa.String(80), nullable=False),
        sa.Column(
            "decisions",
            sa.JSON().with_variant(sa.dialects.postgresql.JSONB(), "postgresql"),
            nullable=False,
        ),
        sa.Column("maj_le", sa.DateTime(), nullable=False),
        sa.UniqueConstraint("rapport_id", "relecteur", name="uq_brouillon_rapport_relecteur"),
    )
    op.create_index("ix_brouillons_revue_rapport_id", "brouillons_revue", ["rapport_id"])
