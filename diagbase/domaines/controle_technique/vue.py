"""Données: SQL view of the roadworthiness tests and its column descriptions for the AI.

``v_controles_techniques`` is the only relation the questions about tests may read: one row
per filed test, with its vehicle, its centre, the defect counts and the validity. Each version
of the SQL is frozen once a migration has shipped it (``0013_controle_technique`` creates
version 1).
"""

from __future__ import annotations

from diagbase.domaines.contrat import ViewSpec

VIEW_NAME = "v_controles_techniques"
VIEW_VERSION = 1

# Column name -> French description, given to the AI and to the expert filter builder.
VIEW_COLUMNS: dict[str, str] = {
    "controle_id": "identifiant du contrôle technique",
    "type_document": "code du type de document (CT_PERIODIQUE, CT_CONTRE_VISITE)",
    "type_libelle": "libellé du type de document",
    "date_controle": "date du contrôle (date)",
    "resultat": "résultat écrit (FAVORABLE, DEFAVORABLE_MAJEURE, DEFAVORABLE_CRITIQUE)",
    "date_limite_contre_visite": "date limite de la contre-visite (date, NULL si sans objet)",
    "controle_initial": "contre-visite : date du contrôle initial",
    "date_validite": "date de fin de validité calculée par la règle (NULL si inconnue)",
    "est_valide": "vrai si le contrôle est encore valide aujourd'hui, NULL si inconnu",
    "expire_dans_jours": "nombre de jours avant la fin de validité (négatif = expiré)",
    "kilometrage": "kilométrage relevé, en km",
    "nb_defaillances": "nombre de défaillances relevées",
    "nb_defaillances_majeures": "nombre de défaillances majeures",
    "nb_defaillances_critiques": "nombre de défaillances critiques",
    "vehicule_id": "identifiant interne du véhicule",
    "immatriculation": "immatriculation du véhicule (fictive)",
    "vin": "numéro d'identification du véhicule (VIN, fictif)",
    "marque": "marque du véhicule (fictive)",
    "modele": "modèle du véhicule",
    "categorie": "catégorie du véhicule (M1, N1…)",
    "energie": "énergie du véhicule (essence, gazole, électrique…)",
    "date_premiere_immatriculation": "date de première immatriculation (date)",
    "centre_id": "identifiant interne du centre de contrôle",
    "centre": "raison sociale du centre de contrôle",
    "numero_agrement": "numéro d'agrément du centre (fictif)",
    "ville_centre": "ville du centre de contrôle",
    "controleur": "nom du contrôleur",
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
        jours = "(c.date_validite - CURRENT_DATE)"
    else:
        jours = "CAST(julianday(c.date_validite) - julianday(CURRENT_DATE) AS INTEGER)"
    return f"""
CREATE VIEW {VIEW_NAME} AS
SELECT
    c.id AS controle_id,
    c.type_diagnostic AS type_document,
    t.libelle AS type_libelle,
    c.date_controle,
    c.resultat,
    c.date_limite_contre_visite,
    c.controle_initial,
    c.date_validite,
    CASE WHEN c.date_validite IS NULL THEN NULL
         ELSE (c.date_validite >= CURRENT_DATE) END AS est_valide,
    {jours} AS expire_dans_jours,
    c.kilometrage,
    (SELECT COUNT(*) FROM defaillances d WHERE d.controle_id = c.id) AS nb_defaillances,
    (SELECT COUNT(*) FROM defaillances d
      WHERE d.controle_id = c.id AND d.gravite = 'MAJEURE') AS nb_defaillances_majeures,
    (SELECT COUNT(*) FROM defaillances d
      WHERE d.controle_id = c.id AND d.gravite = 'CRITIQUE') AS nb_defaillances_critiques,
    v.id AS vehicule_id,
    COALESCE(c.immatriculation, v.immatriculation) AS immatriculation,
    v.vin,
    v.marque,
    v.modele,
    v.categorie,
    v.energie,
    v.date_premiere_immatriculation,
    s.id AS centre_id,
    s.raison_sociale AS centre,
    s.numero_agrement,
    s.ville AS ville_centre,
    c.controleur,
    c.synthese,
    c.niveau_confiance,
    r.id AS rapport_id,
    r.fichier_source,
    r.score_qualite
FROM controles_techniques c
JOIN vehicules v ON v.id = c.vehicule_id
JOIN centres_controle s ON s.id = c.centre_id
JOIN types_diagnostic t ON t.code = c.type_diagnostic
JOIN rapports r ON r.id = c.rapport_id
"""


VIEW = ViewSpec(name=VIEW_NAME, columns=VIEW_COLUMNS, sql=view_sql, version=VIEW_VERSION)
