"""recherche par le sens en option : colonne vecteur des passages (issue #134)

Revision ID: 0019
Revises: 0018

Without effect when the option is inactive (``DIAGBASE_EMBEDDINGS_MODEL`` empty, the default):
nothing is created. Active: ``passages.vecteur`` is added (PostgreSQL: type ``vector`` of
pgvector, created if available; SQLite: JSON text), see :mod:`diagbase.vecteurs`. The option can
also be turned on later: ``diagbase passages --reconstruire`` adds the column and computes the
vectors. Plain ``ALTER TABLE`` in both dialects (SQLite adds a nullable column in place), so the
full-text index, its triggers and the views are left alone. Downgrade drops the column if it
exists.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from diagbase.vecteurs import option_active

revision: str = "0019"
down_revision: str | None = "0018"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


# The DDL is frozen here (a migration never changes); diagbase.vecteurs.creer_colonne does the
# same for a base whose option is turned on later.


def _colonne_presente(conn: sa.Connection) -> bool:
    return "vecteur" in {c["name"] for c in sa.inspect(conn).get_columns("passages")}


def upgrade() -> None:
    conn = op.get_bind()
    if not option_active() or _colonne_presente(conn):
        return
    if conn.dialect.name == "postgresql":
        disponible = conn.execute(
            sa.text("SELECT 1 FROM pg_available_extensions WHERE name = 'vector'")
        ).first()
        if disponible is None:
            return  # no pgvector: the option stays without effect (see diagbase.vecteurs)
        op.execute("CREATE EXTENSION IF NOT EXISTS vector")
        op.execute("ALTER TABLE passages ADD COLUMN vecteur vector")
    else:
        op.execute("ALTER TABLE passages ADD COLUMN vecteur TEXT")


def downgrade() -> None:
    if _colonne_presente(op.get_bind()):
        op.execute("ALTER TABLE passages DROP COLUMN vecteur")
