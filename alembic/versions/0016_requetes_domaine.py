"""domaine des requêtes (questions par domaine, issue #201, P3-2)

Revision ID: 0016
Revises: 0015

``requetes.domaine`` is the code of the domain asked (``Domain.code``). Nullable: the rows
written before this revision have no domain, and the questions module reads ``NULL`` as the
real estate domain (the only one that could be asked then). No view reads ``requetes``, so no
view is dropped or recreated.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0016"
down_revision: str | None = "0015"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


# Plain ALTER TABLE, no batch mode: ``retours_requetes`` and ``dictionnaire_alias`` reference
# ``requetes``, so rebuilding it under SQLite would break their foreign keys. SQLite adds a
# nullable column and drops an unindexed one (3.35+) in place.


def upgrade() -> None:
    op.add_column("requetes", sa.Column("domaine", sa.String(length=32), nullable=True))
    op.create_index("ix_requetes_domaine", "requetes", ["domaine"])


def downgrade() -> None:
    op.drop_index("ix_requetes_domaine", table_name="requetes")
    op.drop_column("requetes", "domaine")
