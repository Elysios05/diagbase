"""baux de location : tables, vue v_baux et droit de lecture (issue #195, P2-3)

Revision ID: 0014
Revises: 0012

``down_revision`` is 0012 for now: the technical inspections showcase is developed in parallel
with a 0013; the project lead chains the two when merging.

No existing table is rebuilt (only new tables), so the existing views are left alone. The
read-only role is refreshed without a list of views: it reads every view of the registry that
exists at this revision.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from diagbase.config import get_settings
from diagbase.domaines.baux.vue import VIEW_NAME, view_sql
from diagbase.views import create_readonly_role

revision: str = "0014"
down_revision: str | None = "0012"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# The view as shipped by this migration (frozen).
VIEW_VERSION = 1


def upgrade() -> None:
    op.create_table(
        "bailleurs",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("cle_identite", sa.String(length=80), nullable=False, unique=True),
        sa.Column("identifiant", sa.String(length=80), nullable=False),
        sa.Column("nom", sa.String(length=200), nullable=False),
        sa.Column("adresse", sa.String(length=300)),
    )
    op.create_table(
        "ref_bailleurs",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("identifiant", sa.String(length=80), nullable=False, unique=True),
        sa.Column("nom", sa.String(length=200), nullable=False),
        sa.Column("adresse", sa.String(length=300)),
    )
    op.create_table(
        "baux",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("rapport_id", sa.Integer(), sa.ForeignKey("rapports.id"), nullable=False),
        sa.Column("bailleur_id", sa.Integer(), sa.ForeignKey("bailleurs.id"), nullable=False),
        sa.Column(
            "type_diagnostic",
            sa.String(length=32),
            sa.ForeignKey("types_diagnostic.code"),
            nullable=False,
        ),
        sa.Column("cle_logement", sa.String(length=400), nullable=False),
        sa.Column("adresse", sa.String(length=300), nullable=False),
        sa.Column("code_postal", sa.String(length=10)),
        sa.Column("ville", sa.String(length=120)),
        sa.Column("type_logement", sa.String(length=80)),
        sa.Column("surface", sa.Float()),
        sa.Column("nb_pieces", sa.Float()),
        sa.Column("lot", sa.String(length=40)),
        sa.Column("date_signature", sa.Date()),
        sa.Column("date_effet", sa.Date(), nullable=False),
        sa.Column("duree_mois", sa.Integer(), nullable=False),
        sa.Column("date_fin", sa.Date(), nullable=False),
        sa.Column("loyer_hc", sa.Float(), nullable=False),
        sa.Column("charges", sa.Float()),
        sa.Column("modalite_charges", sa.String(length=16)),
        sa.Column("depot_garantie", sa.Float()),
        sa.Column("indice_reference", sa.String(length=120)),
        sa.Column("synthese", sa.Text()),
        sa.Column("niveau_confiance", sa.Float()),
        sa.Column("extrait_justificatif", sa.Text()),
        sa.Column("maj_le", sa.DateTime(), nullable=False),
        sa.UniqueConstraint("bailleur_id", "cle_logement", "date_effet", name="uq_baux_identite"),
    )
    op.create_index("ix_baux_rapport_id", "baux", ["rapport_id"])
    op.create_index("ix_baux_bailleur_id", "baux", ["bailleur_id"])
    op.create_table(
        "locataires_bail",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "bail_id", sa.Integer(), sa.ForeignKey("baux.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("nom", sa.String(length=200), nullable=False),
    )
    op.create_index("ix_locataires_bail_bail_id", "locataires_bail", ["bail_id"])
    conn = op.get_bind()
    conn.execute(sa.text(view_sql(conn.dialect.name, VIEW_VERSION)))
    _refresh_role(conn)


def downgrade() -> None:
    conn = op.get_bind()
    conn.execute(sa.text(f"DROP VIEW IF EXISTS {VIEW_NAME}"))
    op.drop_index("ix_locataires_bail_bail_id", table_name="locataires_bail")
    op.drop_table("locataires_bail")
    op.drop_index("ix_baux_bailleur_id", table_name="baux")
    op.drop_index("ix_baux_rapport_id", table_name="baux")
    op.drop_table("baux")
    op.drop_table("ref_bailleurs")
    op.drop_table("bailleurs")
    _refresh_role(conn)


def _refresh_role(conn: sa.Connection) -> None:
    settings = get_settings()
    create_readonly_role(conn, settings.readonly_password, settings.sql_timeout_ms)
