"""SQL views and the PostgreSQL read-only role (SPEC §7).

``v_diagnostics_complets`` is the only relation natural-language queries may read. It is a
flattened, read-only projection of the pivot table: a value is corrected in one place
(the underlying tables) and the view reflects it.
"""

from __future__ import annotations

import re
from collections.abc import Sequence

from sqlalchemy import Connection, text

VIEW_NAME = "v_diagnostics_complets"

# Column name -> French description, exposed to the AI and the expert filter builder.
VIEW_COLUMNS: dict[str, str] = {
    "diagnostic_id": "identifiant du diagnostic",
    "type_diagnostic": (
        "code du type (DPE, AMIANTE, PLOMB, ELECTRICITE, GAZ, TERMITES, ERP, CARREZ)"
    ),
    "type_libelle": "libellé du type de diagnostic",
    "archetype": "binaire | valeur | composite",
    "date_visite": "date de la visite (date)",
    "date_validite": "date de fin de validité (date, NULL = illimitée)",
    "est_valide": "vrai si encore valide aujourd'hui, faux si expiré, NULL si inconnu",
    "validite_illimitee": "vrai si la règle du type accorde une validité illimitée",
    "expire_dans_jours": "nombre de jours avant expiration (négatif = expiré, NULL = illimité)",
    "resultat_binaire": (
        "présence (vrai) / absence (faux) pour amiante, plomb, termites ; "
        "ERP : exposé à au moins un risque"
    ),
    "valeur": (
        "valeur principale en unité canonique (DPE : kWh/m²/an ; plomb : mg/cm² ; Carrez : m²)"
    ),
    "unite": "unité canonique de la valeur",
    "classe": "classe énergie DPE (A à G)",
    "classe_ges": "classe GES DPE (A à G)",
    "emissions_ges": "émissions de GES DPE en kgCO2/m²/an",
    "nb_points_controle": "nombre de points de contrôle (électricité, gaz)",
    "nb_anomalies": "nombre de points de contrôle en anomalie (électricité, gaz)",
    "verdict": (
        "verdict calculé : présence / absence / sans anomalie / avec anomalies / "
        "exposé / non exposé / classe"
    ),
    "zone_sismicite": "ERP : zone de sismicité (1 à 5)",
    "synthese": "synthèse du rapport",
    "niveau_confiance": "confiance de l'extraction (0 à 1)",
    "bien_id": "identifiant du bien",
    "adresse": "adresse du bien",
    "code_postal": "code postal",
    "ville": "ville",
    "type_bien": "APPARTEMENT | MAISON | LOCAL | IMMEUBLE",
    "lot": "numéro de lot",
    "annee_construction": "année de construction",
    "surface": "surface en m²",
    "reference_cadastrale": "référence cadastrale",
    "diagnostiqueur": "raison sociale du diagnostiqueur",
    "numero_certification": "numéro de certification du diagnostiqueur",
    "organisme_certificateur": "organisme certificateur",
    "rapport_id": "identifiant du rapport source",
    "fichier_source": "nom du fichier PDF source",
    "score_qualite": "score qualité du rapport (0 à 100)",
}


VIEW_VERSION = 3


def view_sql(dialect: str, version: int = VIEW_VERSION) -> str:
    """SQL of the view. ``version`` lets each migration recreate the view it shipped."""
    if version == 1:
        validite = "(d.date_validite IS NULL OR d.date_validite >= CURRENT_DATE)"
        illimitee = ""
    else:
        validite = (
            "CASE WHEN d.date_validite IS NOT NULL THEN (d.date_validite >= CURRENT_DATE) "
            "WHEN d.validite_illimitee THEN (1 = 1) ELSE NULL END"
        )
        illimitee = "\n    d.validite_illimitee,"
    if dialect == "postgresql":
        expire = "(d.date_validite - CURRENT_DATE)"
    else:
        expire = "CAST(julianday(d.date_validite) - julianday(CURRENT_DATE) AS INTEGER)"
    return f"""
CREATE VIEW {VIEW_NAME} AS
SELECT
    d.id AS diagnostic_id,
    d.type_diagnostic,
    t.libelle AS type_libelle,
    d.archetype,
    d.date_visite,
    d.date_validite,
    {validite} AS est_valide,
    {expire} AS expire_dans_jours,{illimitee}
    d.resultat_binaire,
    d.valeur,
    d.unite,
    d.classe,
    (SELECT m.valeur_texte FROM mesures m
      WHERE m.diagnostic_id = d.id AND m.parametre = 'classe_ges') AS classe_ges,
    (SELECT m.valeur FROM mesures m
      WHERE m.diagnostic_id = d.id AND m.parametre = 'emissions_ges') AS emissions_ges,
    (SELECT m.valeur FROM mesures m
      WHERE m.diagnostic_id = d.id AND m.parametre = 'zone_sismicite') AS zone_sismicite,
    (SELECT COUNT(*) FROM points_controle p WHERE p.diagnostic_id = d.id) AS nb_points_controle,
    (SELECT COUNT(*) FROM points_controle p
      WHERE p.diagnostic_id = d.id AND p.resultat = 'ANOMALIE') AS nb_anomalies,
    CASE
      WHEN d.type_diagnostic = 'ERP' THEN
        CASE WHEN d.resultat_binaire IS NULL THEN NULL
             WHEN d.resultat_binaire THEN 'exposé' ELSE 'non exposé' END
      WHEN d.archetype = 'composite' THEN
        CASE WHEN EXISTS (SELECT 1 FROM points_controle p
                          WHERE p.diagnostic_id = d.id AND p.resultat = 'ANOMALIE')
             THEN 'avec anomalies' ELSE 'sans anomalie' END
      WHEN d.archetype = 'binaire' OR d.type_diagnostic = 'PLOMB' THEN
        CASE WHEN d.resultat_binaire IS NULL THEN NULL
             WHEN d.resultat_binaire THEN 'présence' ELSE 'absence' END
      WHEN d.type_diagnostic = 'CARREZ' THEN NULL
      ELSE d.classe
    END AS verdict,
    d.synthese,
    d.niveau_confiance,
    b.id AS bien_id,
    b.adresse,
    b.code_postal,
    b.ville,
    b.type_bien,
    b.lot,
    b.annee_construction,
    b.surface,
    b.reference_cadastrale,
    g.raison_sociale AS diagnostiqueur,
    g.numero_certification,
    g.organisme_certificateur,
    r.id AS rapport_id,
    r.fichier_source,
    r.score_qualite
FROM diagnostics d
JOIN biens b ON b.id = d.bien_id
JOIN diagnostiqueurs g ON g.id = d.diagnostiqueur_id
JOIN types_diagnostic t ON t.code = d.type_diagnostic
JOIN rapports r ON r.id = d.rapport_id
WHERE d.statut = 'actif'
"""


def create_views(conn: Connection, version: int = VIEW_VERSION) -> None:
    conn.execute(text(f"DROP VIEW IF EXISTS {VIEW_NAME}"))
    conn.execute(text(view_sql(conn.dialect.name, version)))


def drop_views(conn: Connection) -> None:
    conn.execute(text(f"DROP VIEW IF EXISTS {VIEW_NAME}"))


READONLY_ROLE = "diagbase_lecture"


_IDENTIFIER = re.compile(r"[a-z_][a-z0-9_]*")


def registered_views(conn: Connection) -> list[str]:
    """Views of every registered domain that exist in this database, in registry order.

    Merged migrations call :func:`create_readonly_role` without ``views``: at their revision,
    the view of a domain added later does not exist yet, so it is left out.
    """
    # Imported here: the registry imports the services, which import this module (via models).
    from diagbase.domaines import DOMAINES

    names = [domain.view.name for domain in DOMAINES.values()]
    return [
        name
        for name in names
        if conn.execute(text("SELECT to_regclass(:v) IS NOT NULL"), {"v": name}).scalar()
    ]


def create_readonly_role(
    conn: Connection,
    password: str,
    timeout_ms: int = 5000,
    views: Sequence[str] | None = None,
) -> None:
    """Create (or refresh) the PostgreSQL role used to run NL queries: SELECT on the views only.

    ``views``: the views it may read; ``None`` = :func:`registered_views`. Any right granted
    before on another table or view is revoked.
    """
    for name in views or ():
        if not _IDENTIFIER.fullmatch(name):
            raise ValueError(f"nom de vue invalide : {name!r}")
    if conn.dialect.name != "postgresql":
        return
    pwd = password.replace("'", "''")
    conn.execute(
        text(
            f"""
DO $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{READONLY_ROLE}') THEN
    CREATE ROLE {READONLY_ROLE} LOGIN PASSWORD '{pwd}';
  END IF;
  EXECUTE format('GRANT CONNECT ON DATABASE %I TO {READONLY_ROLE}', current_database());
EXCEPTION WHEN insufficient_privilege THEN
  RAISE NOTICE 'rôle lecture seule non créé (privilèges insuffisants)';
END $$;
"""
        )
    )
    exists = conn.execute(
        text("SELECT 1 FROM pg_roles WHERE rolname = :r"), {"r": READONLY_ROLE}
    ).scalar()
    if not exists:
        return
    conn.execute(text(f"REVOKE ALL ON ALL TABLES IN SCHEMA public FROM {READONLY_ROLE}"))
    conn.execute(text(f"GRANT USAGE ON SCHEMA public TO {READONLY_ROLE}"))
    for name in registered_views(conn) if views is None else views:
        conn.execute(text(f"GRANT SELECT ON {name} TO {READONLY_ROLE}"))
    conn.execute(text(f"ALTER ROLE {READONLY_ROLE} SET default_transaction_read_only = on"))
    conn.execute(text(f"ALTER ROLE {READONLY_ROLE} SET statement_timeout = {int(timeout_ms)}"))


# --- Full-text search on ``passages`` (issue #130) ------------------------------------

# PostgreSQL text search configuration: French stemming after removing accents, so that
# « isolés » and « isolation » share the root « isol ».
FULLTEXT_CONFIG = "diagbase_fr"
# SQLite: external-content FTS5 table kept in sync with ``passages`` by triggers.
FTS_TABLE = "passages_fts"

_PG_FULLTEXT = [
    "CREATE EXTENSION IF NOT EXISTS unaccent",
    f"""
DO $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_ts_config WHERE cfgname = '{FULLTEXT_CONFIG}') THEN
    CREATE TEXT SEARCH CONFIGURATION {FULLTEXT_CONFIG} (COPY = french);
    ALTER TEXT SEARCH CONFIGURATION {FULLTEXT_CONFIG}
      ALTER MAPPING FOR hword, hword_part, word WITH unaccent, french_stem;
  END IF;
END $$;
""",
    # The two-argument to_tsvector is IMMUTABLE, which a generated column requires.
    f"""
ALTER TABLE passages ADD COLUMN recherche tsvector
  GENERATED ALWAYS AS (to_tsvector('{FULLTEXT_CONFIG}'::regconfig, texte)) STORED
""",
    "CREATE INDEX ix_passages_recherche ON passages USING GIN (recherche)",
]

_SQLITE_FULLTEXT = [
    f"""
CREATE VIRTUAL TABLE {FTS_TABLE} USING fts5(
  texte, content='passages', content_rowid='id', tokenize='unicode61 remove_diacritics 2'
)
""",
    f"""
CREATE TRIGGER passages_fts_ai AFTER INSERT ON passages BEGIN
  INSERT INTO {FTS_TABLE}(rowid, texte) VALUES (new.id, new.texte);
END
""",
    f"""
CREATE TRIGGER passages_fts_ad AFTER DELETE ON passages BEGIN
  INSERT INTO {FTS_TABLE}({FTS_TABLE}, rowid, texte) VALUES ('delete', old.id, old.texte);
END
""",
    f"""
CREATE TRIGGER passages_fts_au AFTER UPDATE ON passages BEGIN
  INSERT INTO {FTS_TABLE}({FTS_TABLE}, rowid, texte) VALUES ('delete', old.id, old.texte);
  INSERT INTO {FTS_TABLE}(rowid, texte) VALUES (new.id, new.texte);
END
""",
]


def create_fulltext(conn: Connection) -> None:
    """Full-text index of ``passages`` (the table must exist). The read-only role gets no right
    on it: natural-language SQL stays on the view."""
    statements = {"postgresql": _PG_FULLTEXT, "sqlite": _SQLITE_FULLTEXT}.get(conn.dialect.name, [])
    for statement in statements:
        conn.execute(text(statement))


def drop_fulltext(conn: Connection) -> None:
    """Undo ``create_fulltext`` (before ``passages`` is dropped). The ``unaccent`` extension is
    left installed: it may have been there before."""
    if conn.dialect.name == "postgresql":
        conn.execute(text("DROP INDEX IF EXISTS ix_passages_recherche"))
        conn.execute(text("ALTER TABLE IF EXISTS passages DROP COLUMN IF EXISTS recherche"))
        conn.execute(text(f"DROP TEXT SEARCH CONFIGURATION IF EXISTS {FULLTEXT_CONFIG}"))
    elif conn.dialect.name == "sqlite":
        for trigger in ("passages_fts_ai", "passages_fts_ad", "passages_fts_au"):
            conn.execute(text(f"DROP TRIGGER IF EXISTS {trigger}"))
        conn.execute(text(f"DROP TABLE IF EXISTS {FTS_TABLE}"))
