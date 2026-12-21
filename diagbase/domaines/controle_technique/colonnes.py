"""Interface: French headings of the columns of ``v_controles_techniques``, written by hand.

Every column of the view (:data:`diagbase.domaines.controle_technique.vue.VIEW`) has its heading
here (a test checks it); the questions screen never shows a technical name.
"""

from __future__ import annotations

COLUMN_LABELS: dict[str, str] = {
    "controle_id": "N° du contrôle",
    "type_document": "Code du type",
    "type_libelle": "Type de document",
    "date_controle": "Date du contrôle",
    "resultat": "Résultat",
    "date_limite_contre_visite": "Contre-visite avant le",
    "controle_initial": "Contrôle initial du",
    "date_validite": "Valide jusqu'au",
    "est_valide": "Encore valide",
    "expire_dans_jours": "Expire dans (jours)",
    "kilometrage": "Kilométrage (km)",
    "nb_defaillances": "Défaillances",
    "nb_defaillances_majeures": "Défaillances majeures",
    "nb_defaillances_critiques": "Défaillances critiques",
    "vehicule_id": "N° du véhicule",
    "immatriculation": "Immatriculation",
    "vin": "VIN",
    "marque": "Marque",
    "modele": "Modèle",
    "categorie": "Catégorie",
    "energie": "Énergie",
    "date_premiere_immatriculation": "Première immatriculation",
    "centre_id": "N° du centre",
    "centre": "Centre de contrôle",
    "numero_agrement": "Agrément du centre",
    "ville_centre": "Ville du centre",
    "controleur": "Contrôleur",
    "synthese": "Synthèse",
    "niveau_confiance": "Confiance de l'extraction",
    "rapport_id": "N° du rapport",
    "fichier_source": "Fichier source",
    "score_qualite": "Score qualité",
}
