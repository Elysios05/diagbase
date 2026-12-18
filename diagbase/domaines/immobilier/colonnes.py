"""Interface: French headings of the view columns, written by hand (issue #24).

The questions screen never shows a technical column name: every column of the domain's view
(:data:`diagbase.domaines.immobilier.vue.VIEW`) has its heading here (a test checks it).
Moved from ``diagbase.api.colonnes`` as is (P1-8); that module re-exports it until P1-10.
"""

from __future__ import annotations

COLUMN_LABELS: dict[str, str] = {
    "diagnostic_id": "N° du diagnostic",
    "type_diagnostic": "Code du type",
    "type_libelle": "Type de diagnostic",
    "archetype": "Forme du résultat",
    "date_visite": "Date de visite",
    "date_validite": "Fin de validité",
    "est_valide": "Encore valide",
    "validite_illimitee": "Validité illimitée",
    "expire_dans_jours": "Expire dans (jours)",
    "resultat_binaire": "Présence ou exposition",
    "valeur": "Valeur",
    "unite": "Unité",
    "classe": "Classe énergie",
    "classe_ges": "Classe GES",
    "emissions_ges": "Émissions de GES (kgCO₂/m²/an)",
    "nb_points_controle": "Points de contrôle",
    "nb_anomalies": "Anomalies",
    "verdict": "Verdict",
    "zone_sismicite": "Zone de sismicité",
    "synthese": "Synthèse",
    "niveau_confiance": "Confiance de l'extraction",
    "bien_id": "N° du bien",
    "adresse": "Adresse",
    "code_postal": "Code postal",
    "ville": "Ville",
    "type_bien": "Type de bien",
    "lot": "Lot",
    "annee_construction": "Année de construction",
    "surface": "Surface (m²)",
    "reference_cadastrale": "Référence cadastrale",
    "diagnostiqueur": "Diagnostiqueur",
    "numero_certification": "N° de certification",
    "organisme_certificateur": "Organisme certificateur",
    "rapport_id": "N° du rapport",
    "fichier_source": "Fichier source",
    "score_qualite": "Score qualité",
}
