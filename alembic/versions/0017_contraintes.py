"""contraintes de cohérence vérifiées par la base et index mesurés (issue #132)

Revision ID: 0017
Revises: 0016

CHECK constraints for rules the code already keeps (docs/modele.md, « Contraintes de
cohérence ») — none replaces a quality check that sends a report to review. The lists of
values are frozen here: a migration never changes, a later status or role comes with its own
migration.

Three indexes on ``rapports``, kept after measuring the screens and the example questions on
PostgreSQL 16 (docs/choix-techniques.md); the other candidates gained nothing.

PostgreSQL adds each constraint in place (``ALTER TABLE … ADD CONSTRAINT``, which checks the
existing rows). SQLite cannot add a CHECK to a table: ``batch_alter_table`` rebuilds it. Before
that, foreign keys are switched off for the connection: otherwise dropping the old ``rapports``
fails on the rows that reference it (journal, diagnostics…) or cascade-deletes its passages and
value history (``ON DELETE CASCADE``). Every view is
dropped first and recreated after (unchanged), like 0008 and 0011. PostgreSQL keeps its
views and the read-only role's grants untouched.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from diagbase.domaines.baux import vue as vue_baux
from diagbase.domaines.controle_technique import vue as vue_controles
from diagbase.domaines.factures import vue as vue_factures
from diagbase.views import create_views, drop_views

revision: str = "0017"
down_revision: str | None = "0016"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

CONFIANCE = "niveau_confiance IS NULL OR (niveau_confiance >= 0 AND niveau_confiance <= 1)"
ARCHETYPES = "archetype IN ('binaire', 'valeur', 'composite')"

# table -> [(constraint name, condition)], frozen at this revision.
CONSTRAINTS: dict[str, list[tuple[str, str]]] = {
    "types_diagnostic": [("ck_types_diagnostic_archetype", ARCHETYPES)],
    "liasses": [("ck_liasses_nb_pages", "nb_pages >= 1")],
    "rapports": [
        (
            "ck_rapports_statut",
            "statut IN ('DISCOVERED', 'EXTRACTING', 'EXTRACTED', 'PARSED', 'VALIDATED', "
            "'COMMITTED', 'ARCHIVED', 'REVIEW_REQUIRED', 'REJECTED', 'ERROR')",
        ),
        (
            "ck_rapports_compteurs",
            "retry_structure >= 0 AND retry_donnees >= 0 AND tokens_entree >= 0"
            " AND tokens_sortie >= 0 AND cout_ia_estime >= 0",
        ),
        (
            "ck_rapports_pages_liasse",
            "(pages_liasse_debut IS NULL AND pages_liasse_fin IS NULL)"
            " OR (liasse_id IS NOT NULL AND pages_liasse_debut IS NOT NULL"
            " AND pages_liasse_fin IS NOT NULL AND pages_liasse_debut >= 1"
            " AND pages_liasse_fin >= pages_liasse_debut)",
        ),
    ],
    "diagnostics": [
        ("ck_diagnostics_statut", "statut IN ('actif', 'remplace')"),
        ("ck_diagnostics_date_validite", "date_validite IS NULL OR date_validite >= date_visite"),
        ("ck_diagnostics_validite_illimitee", "NOT validite_illimitee OR date_validite IS NULL"),
        ("ck_diagnostics_niveau_confiance", CONFIANCE),
    ],
    "fusions": [
        ("ck_fusions_entite", "entite IN ('bien', 'diagnostiqueur')"),
        ("ck_fusions_annulation", "(annulee_le IS NULL) = (annulee_par IS NULL)"),
    ],
    "scores_historique": [
        ("ck_scores_historique_score", "score >= 0 AND score <= 100"),
        ("ck_scores_historique_nb_erreurs_bloquantes", "nb_erreurs_bloquantes >= 0"),
    ],
    "historique_valeurs": [
        (
            "ck_historique_valeurs_source",
            "source IN ('revue', 'alias', 'fusion', 'relance', 'admin')",
        )
    ],
    "utilisateurs": [("ck_utilisateurs_role", "role IN ('lecteur', 'relecteur', 'admin')")],
    "retours_requetes": [("ck_retours_requetes_verdict", "verdict IN ('juste', 'faux')")],
    "dictionnaire_alias": [
        ("ck_dictionnaire_alias_statut", "statut IN ('propose', 'valide', 'refuse')")
    ],
    "factures": [("ck_factures_niveau_confiance", CONFIANCE)],
    "lignes_facture": [("ck_lignes_facture_position", "position >= 1")],
    "baux": [
        ("ck_baux_duree_mois", "duree_mois > 0"),
        ("ck_baux_date_fin", "date_fin > date_effet"),
        ("ck_baux_niveau_confiance", CONFIANCE),
    ],
    "locataires_bail": [("ck_locataires_bail_position", "position >= 1")],
    "controles_techniques": [("ck_controles_techniques_niveau_confiance", CONFIANCE)],
    "defaillances": [("ck_defaillances_position", "position >= 1")],
}

# name -> columns, all on ``rapports``.
INDEXES = {
    "ix_rapports_maj_le": ["maj_le"],
    "ix_rapports_domaine_maj_le": ["domaine", "maj_le"],
    "ix_rapports_domaine_statut": ["domaine", "statut"],
}

# Rebuilt tables that other tables reference.
PARENTS = (
    "types_diagnostic",
    "liasses",
    "rapports",
    "diagnostics",
    "utilisateurs",
    "factures",
    "baux",
    "controles_techniques",
)

# Views at this revision, at the version they have here (frozen): real estate v3, showcases v1.
SHOWCASE_VIEWS = [
    (vue_factures.VIEW_NAME, vue_factures.view_sql, 1),
    (vue_baux.VIEW_NAME, vue_baux.view_sql, 1),
    (vue_controles.VIEW_NAME, vue_controles.view_sql, 1),
]


def upgrade() -> None:
    conn = op.get_bind()
    _before_rebuild(conn)
    for table, constraints in CONSTRAINTS.items():
        with op.batch_alter_table(table) as batch:
            for name, condition in constraints:
                batch.create_check_constraint(op.f(name), condition)
    _after_rebuild(conn)
    for name, columns in INDEXES.items():
        op.create_index(name, "rapports", columns)


def downgrade() -> None:
    conn = op.get_bind()
    for name in reversed(INDEXES):
        op.drop_index(name, table_name="rapports")
    _before_rebuild(conn)
    for table, constraints in reversed(CONSTRAINTS.items()):
        with op.batch_alter_table(table) as batch:
            for name, _condition in reversed(constraints):
                batch.drop_constraint(op.f(name), type_="check")
    _after_rebuild(conn)


def _before_rebuild(conn: sa.Connection) -> None:
    if conn.dialect.name != "sqlite":
        return
    # Outside a write transaction only (SQLite ignores it inside one): checked just below.
    conn.exec_driver_sql("PRAGMA foreign_keys=OFF")
    if conn.exec_driver_sql("PRAGMA foreign_keys").scalar() and any(
        conn.execute(sa.text(f"SELECT 1 FROM {table} LIMIT 1")).first() for table in PARENTS
    ):
        # A write transaction is already open (SQLite then ignores the PRAGMA): dropping a
        # rebuilt table that other rows reference would fail, or cascade-delete them.
        raise RuntimeError(
            "migration 0017 sous SQLite : les clés étrangères n'ont pas pu être coupées "
            "(une transaction d'écriture est ouverte) ; relancez « alembic upgrade head » seul"
        )
    drop_views(conn)
    for name, _sql, _version in SHOWCASE_VIEWS:
        conn.execute(sa.text(f"DROP VIEW IF EXISTS {name}"))


def _after_rebuild(conn: sa.Connection) -> None:
    if conn.dialect.name != "sqlite":
        return
    create_views(conn, version=3)
    for _name, sql, version in SHOWCASE_VIEWS:
        conn.execute(sa.text(sql(conn.dialect.name, version)))
    # Foreign keys back on for the rest of the run (no-op inside the write transaction:
    # the connection is closed at the end of the run anyway).
    conn.exec_driver_sql("PRAGMA foreign_keys=ON")
