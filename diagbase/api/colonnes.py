"""French headings of the queryable view's columns, written by hand (issue #24).

The questions screen never shows a technical column name: every column of
:data:`diagbase.views.VIEW_COLUMNS` has its heading here (a test checks it), and a column
computed by a query (``COUNT(*) AS nb``…) gets a readable fallback.
"""

from __future__ import annotations

LIBELLES_COLONNES: dict[str, str] = {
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

# Usual names of computed columns (aggregates written by the AI or by hand).
_LIBELLES_CALCULES: dict[str, str] = {
    "nb": "Nombre",
    "nombre": "Nombre",
    "total": "Total",
    "count": "Nombre",
    "moyenne": "Moyenne",
    "minimum": "Minimum",
    "maximum": "Maximum",
}


def libelle_colonne(nom: str) -> str:
    """French heading of a result column: hand-written for the view, readable otherwise."""
    if nom in LIBELLES_COLONNES:
        return LIBELLES_COLONNES[nom]
    cle = nom.strip().lower()
    if cle in _LIBELLES_CALCULES:
        return _LIBELLES_CALCULES[cle]
    if cle.startswith("nb_"):
        return "Nombre de " + cle[3:].replace("_", " ")
    texte = nom.replace("_", " ").strip()
    return texte[:1].upper() + texte[1:] if texte else "Colonne sans nom"
