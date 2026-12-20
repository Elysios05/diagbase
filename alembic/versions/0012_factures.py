"""factures fournisseurs : tables, vue v_factures et droit de lecture (issue #190, P2-1)

Revision ID: 0012
Revises: 0011

No existing table is rebuilt (only new tables), so the existing views are left alone. The
read-only role is refreshed without a list of views: it reads every view of the registry that
exists at this revision (the real estate view and ``v_factures``).
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from diagbase.config import get_settings
from diagbase.domaines.factures.vue import VIEW_NAME, view_sql
from diagbase.views import create_readonly_role

revision: str = "0012"
down_revision: str | None = "0011"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# The view as shipped by this migration (frozen).
VIEW_VERSION = 1


def upgrade() -> None:
    op.create_table(
        "fournisseurs",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("cle_identite", sa.String(length=80), nullable=False, unique=True),
        sa.Column("identifiant", sa.String(length=80), nullable=False),
        sa.Column("raison_sociale", sa.String(length=200), nullable=False),
        sa.Column("tva_intracom", sa.String(length=40)),
        sa.Column("adresse", sa.String(length=300)),
        sa.Column("code_postal", sa.String(length=10)),
        sa.Column("ville", sa.String(length=120)),
    )
    op.create_table(
        "ref_fournisseurs",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("identifiant", sa.String(length=80), nullable=False, unique=True),
        sa.Column("raison_sociale", sa.String(length=200), nullable=False),
        sa.Column("tva_intracom", sa.String(length=40)),
        sa.Column("adresse", sa.String(length=300)),
        sa.Column("code_postal", sa.String(length=10)),
        sa.Column("ville", sa.String(length=120)),
    )
    op.create_table(
        "factures",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("rapport_id", sa.Integer(), sa.ForeignKey("rapports.id"), nullable=False),
        sa.Column(
            "fournisseur_id", sa.Integer(), sa.ForeignKey("fournisseurs.id"), nullable=False
        ),
        sa.Column(
            "type_diagnostic",
            sa.String(length=32),
            sa.ForeignKey("types_diagnostic.code"),
            nullable=False,
        ),
        sa.Column("numero", sa.String(length=80), nullable=False),
        sa.Column("date_facture", sa.Date(), nullable=False),
        sa.Column("date_echeance", sa.Date()),
        sa.Column("devise", sa.String(length=8)),
        sa.Column("facture_origine", sa.String(length=80)),
        sa.Column("client", sa.String(length=200)),
        sa.Column("client_adresse", sa.String(length=300)),
        sa.Column("total_ht", sa.Float()),
        sa.Column("total_tva", sa.Float()),
        sa.Column("total_ttc", sa.Float()),
        sa.Column("synthese", sa.Text()),
        sa.Column("niveau_confiance", sa.Float()),
        sa.Column("extrait_justificatif", sa.Text()),
        sa.Column("maj_le", sa.DateTime(), nullable=False),
        sa.UniqueConstraint("fournisseur_id", "numero", name="uq_factures_identite"),
    )
    op.create_index("ix_factures_rapport_id", "factures", ["rapport_id"])
    op.create_index("ix_factures_fournisseur_id", "factures", ["fournisseur_id"])
    op.create_table(
        "lignes_facture",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "facture_id",
            sa.Integer(),
            sa.ForeignKey("factures.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("code", sa.String(length=16)),
        sa.Column("designation", sa.String(length=300)),
        sa.Column("quantite", sa.Float()),
        sa.Column("prix_unitaire", sa.Float()),
        sa.Column("taux_tva", sa.Float()),
        sa.Column("montant_ht", sa.Float()),
    )
    op.create_index("ix_lignes_facture_facture_id", "lignes_facture", ["facture_id"])
    conn = op.get_bind()
    conn.execute(sa.text(view_sql(conn.dialect.name, VIEW_VERSION)))
    _refresh_role(conn)


def downgrade() -> None:
    conn = op.get_bind()
    conn.execute(sa.text(f"DROP VIEW IF EXISTS {VIEW_NAME}"))
    op.drop_index("ix_lignes_facture_facture_id", table_name="lignes_facture")
    op.drop_table("lignes_facture")
    op.drop_index("ix_factures_fournisseur_id", table_name="factures")
    op.drop_index("ix_factures_rapport_id", table_name="factures")
    op.drop_table("factures")
    op.drop_table("ref_fournisseurs")
    op.drop_table("fournisseurs")
    _refresh_role(conn)


def _refresh_role(conn: sa.Connection) -> None:
    settings = get_settings()
    create_readonly_role(conn, settings.readonly_password, settings.sql_timeout_ms)
