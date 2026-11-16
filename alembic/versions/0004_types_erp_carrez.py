"""types ERP et Carrez : vue v3 (verdict exposé / non exposé, zone de sismicité)

Revision ID: 0004
Revises: 0003
"""

from collections.abc import Sequence

from alembic import op

from diagbase.config import get_settings
from diagbase.views import create_readonly_role, create_views

revision: str = "0004"
down_revision: str | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    conn = op.get_bind()
    create_views(conn, version=3)
    settings = get_settings()
    create_readonly_role(conn, settings.readonly_password, settings.sql_timeout_ms)


def downgrade() -> None:
    conn = op.get_bind()
    create_views(conn, version=2)
    settings = get_settings()
    create_readonly_role(conn, settings.readonly_password, settings.sql_timeout_ms)
