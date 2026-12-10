"""liasses (PDF à plusieurs diagnostics) et positions des champs dans le PDF

Revision ID: 0008
Revises: 0007
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

from diagbase.config import get_settings
from diagbase.views import create_readonly_role, create_views, drop_views

revision: str = "0008"
down_revision: str | None = "0007"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# Same type as ``models.JsonType``: JSON, stored as JSONB on PostgreSQL.
JSON_TYPE = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")


def upgrade() -> None:
    op.create_table(
        "liasses",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("fichier_source", sa.String(length=300), nullable=False),
        sa.Column("chemin_stockage", sa.String(length=500), nullable=False),
        sa.Column("empreinte_sha256", sa.String(length=64), nullable=False),
        sa.Column("nb_pages", sa.Integer(), nullable=False),
        sa.Column("depose_le", sa.DateTime(), nullable=False),
        sa.Column("depose_par", sa.String(length=80), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_liasses"),
        sa.UniqueConstraint("empreinte_sha256", name="uq_liasses_empreinte_sha256"),
    )
    # batch mode: SQLite cannot add a foreign key with a plain ALTER TABLE, so it rebuilds
    # ``rapports``; the view that reads it is dropped first and recreated (unchanged) after.
    conn = op.get_bind()
    drop_views(conn)
    with op.batch_alter_table("rapports") as batch:
        batch.add_column(sa.Column("positions", JSON_TYPE, nullable=True))
        batch.add_column(sa.Column("liasse_id", sa.Integer(), nullable=True))
        batch.add_column(sa.Column("pages_liasse_debut", sa.Integer(), nullable=True))
        batch.add_column(sa.Column("pages_liasse_fin", sa.Integer(), nullable=True))
        batch.create_foreign_key("fk_rapports_liasse_id_liasses", "liasses", ["liasse_id"], ["id"])
        batch.create_index("ix_rapports_liasse_id", ["liasse_id"])
    _restore_view(conn)


def downgrade() -> None:
    conn = op.get_bind()
    drop_views(conn)
    with op.batch_alter_table("rapports") as batch:
        batch.drop_index("ix_rapports_liasse_id")
        batch.drop_constraint("fk_rapports_liasse_id_liasses", type_="foreignkey")
        batch.drop_column("pages_liasse_fin")
        batch.drop_column("pages_liasse_debut")
        batch.drop_column("liasse_id")
        batch.drop_column("positions")
    op.drop_table("liasses")
    _restore_view(conn)


def _restore_view(conn: sa.Connection) -> None:
    # Version 3 = the view as left by 0004; dropping it removed the read-only role's grant.
    create_views(conn, version=3)
    settings = get_settings()
    create_readonly_role(conn, settings.readonly_password, settings.sql_timeout_ms)
