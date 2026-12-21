"""contrôles techniques automobiles : tables, vue v_controles_techniques et droit de lecture
(issue #194, P2-2)

Revision ID: 0013
Revises: 0012

No existing table is rebuilt (only new tables), so the existing views are left alone. The
read-only role is refreshed without a list of views: it reads every view of the registry that
exists at this revision.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from diagbase.config import get_settings
from diagbase.domaines.controle_technique.vue import VIEW_NAME, view_sql
from diagbase.views import create_readonly_role

revision: str = "0013"
down_revision: str | None = "0012"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# The view as shipped by this migration (frozen).
VIEW_VERSION = 1


def upgrade() -> None:
    op.create_table(
        "vehicules",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("cle_identite", sa.String(length=40), nullable=False, unique=True),
        sa.Column("vin", sa.String(length=40), nullable=False),
        sa.Column("immatriculation", sa.String(length=20)),
        sa.Column("marque", sa.String(length=80)),
        sa.Column("modele", sa.String(length=120)),
        sa.Column("categorie", sa.String(length=20)),
        sa.Column("energie", sa.String(length=40)),
        sa.Column("date_premiere_immatriculation", sa.Date()),
    )
    op.create_table(
        "centres_controle",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("cle_identite", sa.String(length=40), nullable=False, unique=True),
        sa.Column("numero_agrement", sa.String(length=40), nullable=False),
        sa.Column("raison_sociale", sa.String(length=200), nullable=False),
        sa.Column("adresse", sa.String(length=300)),
        sa.Column("ville", sa.String(length=120)),
    )
    op.create_table(
        "ref_centres_controle",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("numero_agrement", sa.String(length=40), nullable=False, unique=True),
        sa.Column("raison_sociale", sa.String(length=200), nullable=False),
        sa.Column("adresse", sa.String(length=300)),
        sa.Column("ville", sa.String(length=120)),
        sa.Column("agrement_fin", sa.Date()),
    )
    op.create_table(
        "controles_techniques",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("rapport_id", sa.Integer(), sa.ForeignKey("rapports.id"), nullable=False),
        sa.Column("vehicule_id", sa.Integer(), sa.ForeignKey("vehicules.id"), nullable=False),
        sa.Column("centre_id", sa.Integer(), sa.ForeignKey("centres_controle.id"), nullable=False),
        sa.Column(
            "type_diagnostic",
            sa.String(length=32),
            sa.ForeignKey("types_diagnostic.code"),
            nullable=False,
        ),
        sa.Column("date_controle", sa.Date(), nullable=False),
        sa.Column("resultat", sa.String(length=40)),
        sa.Column("date_limite_contre_visite", sa.Date()),
        sa.Column("controle_initial", sa.Date()),
        sa.Column("date_validite", sa.Date()),
        sa.Column("kilometrage", sa.Float()),
        sa.Column("immatriculation", sa.String(length=20)),
        sa.Column("controleur", sa.String(length=120)),
        sa.Column("numero_agrement_controleur", sa.String(length=40)),
        sa.Column("synthese", sa.Text()),
        sa.Column("niveau_confiance", sa.Float()),
        sa.Column("extrait_justificatif", sa.Text()),
        sa.Column("maj_le", sa.DateTime(), nullable=False),
        sa.UniqueConstraint(
            "vehicule_id", "type_diagnostic", "date_controle", name="uq_controles_identite"
        ),
    )
    op.create_index("ix_controles_techniques_rapport_id", "controles_techniques", ["rapport_id"])
    op.create_index("ix_controles_techniques_vehicule_id", "controles_techniques", ["vehicule_id"])
    op.create_index("ix_controles_techniques_centre_id", "controles_techniques", ["centre_id"])
    op.create_table(
        "defaillances",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "controle_id",
            sa.Integer(),
            sa.ForeignKey("controles_techniques.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("code", sa.String(length=16)),
        sa.Column("libelle", sa.String(length=300)),
        sa.Column("gravite", sa.String(length=16)),
        sa.Column("localisation", sa.String(length=120)),
    )
    op.create_index("ix_defaillances_controle_id", "defaillances", ["controle_id"])
    conn = op.get_bind()
    conn.execute(sa.text(view_sql(conn.dialect.name, VIEW_VERSION)))
    _refresh_role(conn)


def downgrade() -> None:
    conn = op.get_bind()
    conn.execute(sa.text(f"DROP VIEW IF EXISTS {VIEW_NAME}"))
    op.drop_index("ix_defaillances_controle_id", table_name="defaillances")
    op.drop_table("defaillances")
    op.drop_index("ix_controles_techniques_centre_id", table_name="controles_techniques")
    op.drop_index("ix_controles_techniques_vehicule_id", table_name="controles_techniques")
    op.drop_index("ix_controles_techniques_rapport_id", table_name="controles_techniques")
    op.drop_table("controles_techniques")
    op.drop_table("ref_centres_controle")
    op.drop_table("centres_controle")
    op.drop_table("vehicules")
    _refresh_role(conn)


def _refresh_role(conn: sa.Connection) -> None:
    settings = get_settings()
    create_readonly_role(conn, settings.readonly_password, settings.sql_timeout_ms)
