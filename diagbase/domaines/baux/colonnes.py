"""Interface: French headings of the columns of ``v_baux``, written by hand.

Every column of the view (:data:`diagbase.domaines.baux.vue.VIEW`) has its heading here (a
test checks it); the questions screen never shows a technical name.
"""

from __future__ import annotations

COLUMN_LABELS: dict[str, str] = {
    "bail_id": "N° du bail",
    "type_document": "Code du type",
    "type_libelle": "Type de bail",
    "bailleur_id": "N° du bailleur",
    "bailleur": "Bailleur",
    "identifiant_bailleur": "Identifiant du bailleur",
    "locataires": "Locataires",
    "nb_locataires": "Nombre de locataires",
    "adresse": "Adresse du logement",
    "code_postal": "Code postal",
    "ville": "Ville",
    "type_logement": "Type de logement",
    "surface": "Surface (m²)",
    "nb_pieces": "Pièces",
    "lot": "Lot",
    "date_signature": "Signé le",
    "date_effet": "Prise d'effet",
    "duree_mois": "Durée (mois)",
    "date_fin": "Fin du bail",
    "expire_dans_jours": "Fin dans (jours)",
    "loyer_hc": "Loyer HC (€/mois)",
    "charges": "Charges (€/mois)",
    "modalite_charges": "Modalité des charges",
    "depot_garantie": "Dépôt de garantie (€)",
    "indice_reference": "Indice de référence",
    "loyer_m2": "Loyer au m² (€/mois)",
    "synthese": "Synthèse",
    "niveau_confiance": "Confiance de l'extraction",
    "rapport_id": "N° du rapport",
    "fichier_source": "Fichier source",
    "score_qualite": "Score qualité",
}
