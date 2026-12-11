"""historique des valeurs corrigées (issue #131)

Revision ID: 0010
Revises: 0009
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0010"
down_revision: str | None = "0009"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# Same type as ``models.JsonType``: JSON, stored as JSONB on PostgreSQL.
JSON_TYPE = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")


def upgrade() -> None:
    # A new table only: no existing table is rebuilt, so the view is not touched and the
    # read-only role gets no right on it (it keeps seeing only the view).
    op.create_table(
        "historique_valeurs",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("rapport_id", sa.Integer(), nullable=False),
        sa.Column("champ", sa.String(length=200), nullable=False),
        sa.Column("ancienne_valeur", JSON_TYPE, nullable=True),
        sa.Column("nouvelle_valeur", JSON_TYPE, nullable=True),
        sa.Column("source", sa.String(length=16), nullable=False),
        sa.Column("utilisateur_id", sa.Integer(), nullable=True),
        sa.Column("motif", sa.Text(), nullable=True),
        sa.Column("cree_le", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(
            ["rapport_id"],
            ["rapports.id"],
            name="fk_historique_valeurs_rapport_id_rapports",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["utilisateur_id"],
            ["utilisateurs.id"],
            name="fk_historique_valeurs_utilisateur_id_utilisateurs",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_historique_valeurs"),
    )
    op.create_index("ix_historique_valeurs_rapport_id", "historique_valeurs", ["rapport_id"])


def downgrade() -> None:
    op.drop_index("ix_historique_valeurs_rapport_id", table_name="historique_valeurs")
    op.drop_table("historique_valeurs")
