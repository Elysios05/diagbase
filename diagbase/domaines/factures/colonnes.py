"""Interface: French headings of the columns of ``v_factures``, written by hand.

Every column of the view (:data:`diagbase.domaines.factures.vue.VIEW`) has its heading here
(a test checks it); the questions screen never shows a technical name.
"""

from __future__ import annotations

COLUMN_LABELS: dict[str, str] = {
    "facture_id": "N° de la facture",
    "type_document": "Code du type",
    "type_libelle": "Type de document",
    "numero": "Numéro",
    "date_facture": "Date",
    "date_echeance": "Échéance",
    "echeance_depassee": "Échéance dépassée",
    "echeance_dans_jours": "Échéance dans (jours)",
    "devise": "Devise",
    "facture_origine": "Facture d'origine",
    "total_ht": "Total HT (€)",
    "total_tva": "Total TVA (€)",
    "total_ttc": "Total TTC (€)",
    "nb_lignes": "Lignes",
    "fournisseur_id": "N° du fournisseur",
    "fournisseur": "Fournisseur",
    "identifiant_fournisseur": "Identifiant du fournisseur",
    "tva_intracom": "N° de TVA intracommunautaire",
    "code_postal": "Code postal",
    "ville": "Ville",
    "client": "Client",
    "synthese": "Synthèse",
    "niveau_confiance": "Confiance de l'extraction",
    "rapport_id": "N° du rapport",
    "fichier_source": "Fichier source",
    "score_qualite": "Score qualité",
}
