"""Données: SQL view of the supplier invoices and its column descriptions for the AI.

``v_factures`` is the only relation the questions about invoices may read: one row per filed
invoice or credit note, with its supplier and a few computed columns. Each version of the SQL
is frozen once a migration has shipped it (``0012_factures`` creates version 1).
"""

from __future__ import annotations

from diagbase.domaines.contrat import ViewSpec

VIEW_NAME = "v_factures"
VIEW_VERSION = 1

# Column name -> French description, given to the AI and to the expert filter builder.
VIEW_COLUMNS: dict[str, str] = {
    "facture_id": "identifiant de la facture ou de l'avoir",
    "type_document": "code du type de document (FACTURE, AVOIR)",
    "type_libelle": "libellé du type de document",
    "numero": "numéro de la facture ou de l'avoir, tel qu'imprimé",
    "date_facture": "date de la facture (date)",
    "date_echeance": "date d'échéance du paiement (date, NULL si non imprimée)",
    "echeance_depassee": "vrai si la date d'échéance est passée, NULL si inconnue",
    "echeance_dans_jours": "nombre de jours avant l'échéance (négatif = dépassée)",
    "devise": "devise imprimée (EUR)",
    "facture_origine": "avoir : numéro de la facture d'origine",
    "total_ht": "total hors taxes en euros (négatif pour un avoir)",
    "total_tva": "total de la TVA en euros (négatif pour un avoir)",
    "total_ttc": "total toutes taxes comprises en euros (négatif pour un avoir)",
    "nb_lignes": "nombre de lignes de la facture",
    "fournisseur_id": "identifiant interne du fournisseur",
    "fournisseur": "raison sociale du fournisseur",
    "identifiant_fournisseur": "identifiant d'entreprise du fournisseur (fictif)",
    "tva_intracom": "numéro de TVA intracommunautaire du fournisseur (fictif)",
    "code_postal": "code postal du fournisseur",
    "ville": "ville du fournisseur",
    "client": "raison sociale du client facturé",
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
        jours = "(f.date_echeance - CURRENT_DATE)"
    else:
        jours = "CAST(julianday(f.date_echeance) - julianday(CURRENT_DATE) AS INTEGER)"
    return f"""
CREATE VIEW {VIEW_NAME} AS
SELECT
    f.id AS facture_id,
    f.type_diagnostic AS type_document,
    t.libelle AS type_libelle,
    f.numero,
    f.date_facture,
    f.date_echeance,
    CASE WHEN f.date_echeance IS NULL THEN NULL
         ELSE (f.date_echeance < CURRENT_DATE) END AS echeance_depassee,
    {jours} AS echeance_dans_jours,
    f.devise,
    f.facture_origine,
    f.total_ht,
    f.total_tva,
    f.total_ttc,
    (SELECT COUNT(*) FROM lignes_facture l WHERE l.facture_id = f.id) AS nb_lignes,
    s.id AS fournisseur_id,
    s.raison_sociale AS fournisseur,
    s.identifiant AS identifiant_fournisseur,
    s.tva_intracom,
    s.code_postal,
    s.ville,
    f.client,
    f.synthese,
    f.niveau_confiance,
    r.id AS rapport_id,
    r.fichier_source,
    r.score_qualite
FROM factures f
JOIN fournisseurs s ON s.id = f.fournisseur_id
JOIN types_diagnostic t ON t.code = f.type_diagnostic
JOIN rapports r ON r.id = f.rapport_id
"""


VIEW = ViewSpec(name=VIEW_NAME, columns=VIEW_COLUMNS, sql=view_sql, version=VIEW_VERSION)
