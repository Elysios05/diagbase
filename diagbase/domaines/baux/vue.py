"""Données: SQL view of the residential leases and its column descriptions for the AI.

``v_baux`` is the only relation the questions about leases may read: one row per filed lease,
with its landlord, its tenants and a few computed columns (``expire_dans_jours``, ``loyer_m2``;
``date_fin`` is computed when filing). Each version of the SQL is frozen once a migration has
shipped it (``0014_baux`` creates version 1).
"""

from __future__ import annotations

from diagbase.domaines.contrat import ViewSpec

VIEW_NAME = "v_baux"
VIEW_VERSION = 1

# Column name -> French description, given to the AI and to the expert filter builder.
VIEW_COLUMNS: dict[str, str] = {
    "bail_id": "identifiant du bail",
    "type_document": "code du type de bail (BAIL_VIDE, BAIL_MEUBLE)",
    "type_libelle": "libellé du type de bail",
    "bailleur_id": "identifiant interne du bailleur",
    "bailleur": "nom du bailleur",
    "identifiant_bailleur": "identifiant d'entreprise du bailleur (fictif)",
    "locataires": "noms des locataires, séparés par des virgules",
    "nb_locataires": "nombre de locataires",
    "adresse": "adresse du logement loué",
    "code_postal": "code postal du logement",
    "ville": "ville du logement",
    "type_logement": "type de logement tel qu'écrit (appartement, maison, studio)",
    "surface": "surface habitable en m²",
    "nb_pieces": "nombre de pièces principales",
    "lot": "numéro de lot de copropriété",
    "date_signature": "date de signature du bail (date)",
    "date_effet": "date de prise d'effet du bail (date)",
    "duree_mois": "durée du bail en mois",
    "date_fin": "date de fin du bail = date d'effet + durée (date)",
    "expire_dans_jours": "nombre de jours avant la fin du bail (négatif = terminé)",
    "loyer_hc": "loyer hors charges en euros par mois",
    "charges": "charges en euros par mois",
    "modalite_charges": "modalité des charges (PROVISION, FORFAIT)",
    "depot_garantie": "dépôt de garantie en euros",
    "indice_reference": "indice de référence des loyers, tel qu'écrit",
    "loyer_m2": "loyer hors charges en euros par m² et par mois",
    "synthese": "synthèse de l'extraction",
    "niveau_confiance": "confiance de l'extraction (0 à 1)",
    "rapport_id": "identifiant du document source",
    "fichier_source": "nom du fichier source",
    "score_qualite": "score qualité du document (0 à 100)",
}


def view_sql(dialect: str, version: int = VIEW_VERSION) -> str:
    """SQL of the view at ``version`` (only version 1 exists)."""
    if version != 1:
        raise ValueError(f"version inconnue de {VIEW_NAME} : {version}")
    if dialect == "postgresql":
        jours = "(b.date_fin - CURRENT_DATE)"
        noms = (
            "(SELECT string_agg(l.nom, ', ' ORDER BY l.position) "
            "FROM locataires_bail l WHERE l.bail_id = b.id)"
        )
    else:
        jours = "CAST(julianday(b.date_fin) - julianday(CURRENT_DATE) AS INTEGER)"
        noms = (
            "(SELECT group_concat(nom, ', ') FROM (SELECT l.nom FROM locataires_bail l "
            "WHERE l.bail_id = b.id ORDER BY l.position))"
        )
    return f"""
CREATE VIEW {VIEW_NAME} AS
SELECT
    b.id AS bail_id,
    b.type_diagnostic AS type_document,
    t.libelle AS type_libelle,
    s.id AS bailleur_id,
    s.nom AS bailleur,
    s.identifiant AS identifiant_bailleur,
    {noms} AS locataires,
    (SELECT COUNT(*) FROM locataires_bail l WHERE l.bail_id = b.id) AS nb_locataires,
    b.adresse,
    b.code_postal,
    b.ville,
    b.type_logement,
    b.surface,
    b.nb_pieces,
    b.lot,
    b.date_signature,
    b.date_effet,
    b.duree_mois,
    b.date_fin,
    {jours} AS expire_dans_jours,
    b.loyer_hc,
    b.charges,
    b.modalite_charges,
    b.depot_garantie,
    b.indice_reference,
    CASE WHEN b.surface > 0 THEN b.loyer_hc / b.surface END AS loyer_m2,
    b.synthese,
    b.niveau_confiance,
    r.id AS rapport_id,
    r.fichier_source,
    r.score_qualite
FROM baux b
JOIN bailleurs s ON s.id = b.bailleur_id
JOIN types_diagnostic t ON t.code = b.type_diagnostic
JOIN rapports r ON r.id = b.rapport_id
"""


VIEW = ViewSpec(name=VIEW_NAME, columns=VIEW_COLUMNS, sql=view_sql, version=VIEW_VERSION)
