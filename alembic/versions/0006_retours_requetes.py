"""retours juste/faux sur les requêtes et alias du dictionnaire

Revision ID: 0006
Revises: 0005
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0006"
down_revision: str | None = "0005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "retours_requetes",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("requete_id", sa.Integer(), sa.ForeignKey("requetes.id"), nullable=False),
        sa.Column("utilisateur", sa.String(80), nullable=False),
        sa.Column("verdict", sa.String(10), nullable=False),
        sa.Column("commentaire", sa.Text()),
        sa.Column("cree_le", sa.DateTime(), nullable=False),
        sa.UniqueConstraint("requete_id", "utilisateur", name="uq_retour_requete_user"),
    )
    op.create_index("ix_retours_requetes_requete_id", "retours_requetes", ["requete_id"])
    op.create_table(
        "dictionnaire_alias",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("colonne", sa.String(40), nullable=False),
        sa.Column("terme", sa.String(120), nullable=False),
        sa.Column("valeur", sa.String(120), nullable=False),
        sa.Column("statut", sa.String(10), nullable=False),
        sa.Column("propose_par", sa.String(80), nullable=False),
        sa.Column("requete_id", sa.Integer(), sa.ForeignKey("requetes.id")),
        sa.Column("cree_le", sa.DateTime(), nullable=False),
        sa.Column("decide_par", sa.String(80)),
        sa.Column("decide_le", sa.DateTime()),
        sa.UniqueConstraint("colonne", "terme", name="uq_alias_colonne_terme"),
    )


def downgrade() -> None:
    op.drop_table("dictionnaire_alias")
    op.drop_index("ix_retours_requetes_requete_id", table_name="retours_requetes")
    op.drop_table("retours_requetes")
