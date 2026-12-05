"""validite_illimitee: an unknown validity is no longer read as "valid"

Revision ID: 0002
Revises: 0001
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from diagbase.config import get_settings
from diagbase.views import create_readonly_role, create_views, drop_views

revision: str = "0002"
down_revision: str | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    conn = op.get_bind()
    drop_views(conn)
    with op.batch_alter_table("diagnostics") as batch:
        batch.add_column(
            sa.Column("validite_illimitee", sa.Boolean(), nullable=False, server_default=sa.false())
        )
    # Existing rows: NULL validity of a negative binary result was the "unlimited" case.
    op.execute(
        "UPDATE diagnostics SET validite_illimitee = (resultat_binaire = false) "
        "WHERE date_validite IS NULL AND resultat_binaire IS NOT NULL "
        "AND type_diagnostic IN ('AMIANTE', 'PLOMB')"
    )
    create_views(conn, version=2)
    settings = get_settings()
    create_readonly_role(conn, settings.readonly_password, settings.sql_timeout_ms)


def downgrade() -> None:
    conn = op.get_bind()
    drop_views(conn)
    with op.batch_alter_table("diagnostics") as batch:
        batch.drop_column("validite_illimitee")
    create_views(conn, version=1)
