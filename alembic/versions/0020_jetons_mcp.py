"""jetons personnels du serveur MCP (issue #216)

Revision ID: 0020
Revises: 0019

``jetons_mcp``: one row per personal token of the MCP server, created by an administrator for
an account. Only the SHA-256 of the token is stored. The role is read from ``utilisateurs`` at
every call. A new table: nothing else is touched, downgrade drops it.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0020"
down_revision: str | None = "0019"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "jetons_mcp",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("utilisateur_id", sa.Integer(), nullable=False),
        sa.Column("libelle", sa.String(120), nullable=False),
        sa.Column("empreinte", sa.String(64), nullable=False),
        sa.Column("prefixe", sa.String(16), nullable=False),
        sa.Column("cree_le", sa.DateTime(), nullable=False),
        sa.Column("cree_par", sa.String(80), nullable=False),
        sa.Column("expire_le", sa.DateTime(), nullable=True),
        sa.Column("revoque_le", sa.DateTime(), nullable=True),
        sa.Column("revoque_par", sa.String(80), nullable=True),
        sa.Column("derniere_utilisation", sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(
            ["utilisateur_id"],
            ["utilisateurs.id"],
            name="fk_jetons_mcp_utilisateur_id_utilisateurs",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_jetons_mcp"),
        sa.UniqueConstraint("empreinte", name="uq_jetons_mcp_empreinte"),
    )
    op.create_index("ix_jetons_mcp_utilisateur_id", "jetons_mcp", ["utilisateur_id"])


def downgrade() -> None:
    op.drop_index("ix_jetons_mcp_utilisateur_id", table_name="jetons_mcp")
    op.drop_table("jetons_mcp")
