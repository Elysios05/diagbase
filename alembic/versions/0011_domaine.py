"""domaine des rapports et des types de document (socle de la phase 2, issue #183)

Revision ID: 0011
Revises: 0010
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from diagbase.config import get_settings
from diagbase.views import create_readonly_role, create_views, drop_views

revision: str = "0011"
down_revision: str | None = "0010"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# The only domain that exists at this revision: every existing row belongs to it.
IMMOBILIER = "immobilier"


def upgrade() -> None:
    # batch mode: SQLite rebuilds both tables; the view reads them, so it is dropped first and
    # recreated (unchanged) after, like 0008.
    conn = op.get_bind()
    drop_views(conn)
    with op.batch_alter_table("rapports") as batch:
        # Nullable: filled at upload when the domain is chosen, otherwise at extraction.
        batch.add_column(sa.Column("domaine", sa.String(length=32), nullable=True))
        batch.create_index("ix_rapports_domaine", ["domaine"])
    op.execute(sa.text("UPDATE rapports SET domaine = :d").bindparams(d=IMMOBILIER))
    with op.batch_alter_table("types_diagnostic") as batch:
        batch.add_column(
            sa.Column(
                "domaine",
                sa.String(length=32),
                nullable=False,
                server_default=IMMOBILIER,
            )
        )
    _restore_view(conn)


def downgrade() -> None:
    conn = op.get_bind()
    drop_views(conn)
    with op.batch_alter_table("types_diagnostic") as batch:
        batch.drop_column("domaine")
    with op.batch_alter_table("rapports") as batch:
        batch.drop_index("ix_rapports_domaine")
        batch.drop_column("domaine")
    _restore_view(conn)


def _restore_view(conn: sa.Connection) -> None:
    # Version 3 = the real estate view as left by 0004 (the only view at this revision);
    # dropping it removed the read-only role's grant.
    create_views(conn, version=3)
    settings = get_settings()
    create_readonly_role(conn, settings.readonly_password, settings.sql_timeout_ms)
