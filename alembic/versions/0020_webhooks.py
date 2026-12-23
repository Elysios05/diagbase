"""webhooks signés et journal de leurs envois (issue #215)

Revision ID: 0020
Revises: 0019

Two new tables, nothing else changes: ``webhooks`` (address, secret, events, optional domain)
and ``webhook_envois`` (one row per delivery: exact body, attempts, next try, last answer).
Downgrade drops both.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "0020"
down_revision: str | None = "0019"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

JSON = sa.JSON().with_variant(JSONB(), "postgresql")


def upgrade() -> None:
    op.create_table(
        "webhooks",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("url", sa.String(length=500), nullable=False),
        sa.Column("secret", sa.String(length=200), nullable=False),
        sa.Column("evenements", JSON, nullable=False),
        sa.Column("domaine", sa.String(length=40)),
        sa.Column("actif", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("cree_par", sa.String(length=80), nullable=False),
        sa.Column("cree_le", sa.DateTime(), nullable=False),
    )
    op.create_table(
        "webhook_envois",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "webhook_id",
            sa.Integer(),
            sa.ForeignKey("webhooks.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("evenement", sa.String(length=40), nullable=False),
        sa.Column("rapport_id", sa.Integer()),
        sa.Column("corps", sa.Text(), nullable=False),
        sa.Column("statut", sa.String(length=20), nullable=False),
        sa.Column("tentatives", sa.Integer(), nullable=False),
        sa.Column("prochain_essai", sa.DateTime()),
        sa.Column("dernier_code", sa.Integer()),
        sa.Column("derniere_erreur", sa.Text()),
        sa.Column("cree_le", sa.DateTime(), nullable=False),
        sa.Column("envoye_le", sa.DateTime()),
    )
    op.create_index("ix_webhook_envois_webhook_id", "webhook_envois", ["webhook_id"])
    op.create_index("ix_webhook_envois_prochain_essai", "webhook_envois", ["prochain_essai"])
    op.create_index("ix_webhook_envois_cree_le", "webhook_envois", ["cree_le"])


def downgrade() -> None:
    op.drop_index("ix_webhook_envois_cree_le", table_name="webhook_envois")
    op.drop_index("ix_webhook_envois_prochain_essai", table_name="webhook_envois")
    op.drop_index("ix_webhook_envois_webhook_id", table_name="webhook_envois")
    op.drop_table("webhook_envois")
    op.drop_table("webhooks")
