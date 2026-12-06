"""Prompts: common absolute rules + per-type instructions + the type's JSON schema."""

from __future__ import annotations

import json

from diagbase.extraction.schemas import json_schema_for
from diagbase.referentiel import TypeDiagnostic, get_type

SYSTEM_PROMPT = """Tu extrais des données de rapports de diagnostic immobilier français.
Tu réponds UNIQUEMENT par un objet JSON conforme au schéma fourni, sans texte autour.

Règles absolues :
1. Un champ absent du document vaut null. Ne devine jamais, ne complète jamais.
2. Ne déduis jamais un verdict qui n'est pas écrit (par exemple : pas de « ABSENCE » parce
   qu'aucun matériau n'est listé ; pas de classe calculée à partir d'une valeur).
3. Recopie les nombres à l'identique avec l'unité d'origine, telle qu'écrite (ne convertis
   pas). Utilise le point comme séparateur décimal dans le JSON.
4. Vocabulaires imposés : utilise exactement les valeurs du schéma ; une valeur écrite qui
   n'y correspond pas s'écrit « AUTRE: <texte du document> ».
5. niveau_confiance (0 à 1) et extrait_justificatif (citation EXACTE, mot pour mot, de la
   phrase du document qui porte le résultat principal) sont obligatoires.
6. alertes : liste en français de tout ce qui est douteux (texte illisible, valeurs
   contradictoires, champ attendu introuvable).
   Un verdict (présence / absence, exposé / non exposé, classe, résultat d'un point de
   contrôle) illisible ou ambigu (texte OCR abîmé) vaut null, avec l'alerte
   « verdict illisible : <chemin du champ> ». Un verdict vide part en revue ; un verdict
   faux, jamais.
7. Les dates sont au format AAAA-MM-JJ."""

TYPE_INSTRUCTIONS: dict[TypeDiagnostic, str] = {
    TypeDiagnostic.DPE: (
        "Diagnostic de performance énergétique : relève la consommation d'énergie primaire "
        "et les émissions de GES (valeur + unité écrites), la classe énergie et la classe GES "
        "telles qu'imprimées (A à G)."
    ),
    TypeDiagnostic.AMIANTE: (
        "Repérage amiante : presence_amiante = la conclusion écrite (PRESENCE / ABSENCE) ; "
        "liste chaque matériau examiné avec sa localisation et son résultat écrit."
    ),
    TypeDiagnostic.PLOMB: (
        "CREP : concentration maximale (valeur + unité écrites), nombre d'unités de diagnostic, "
        "presence_plomb seulement si le document dit explicitement si le seuil est dépassé."
    ),
    TypeDiagnostic.ELECTRICITE: (
        "Installation électrique : liste TOUS les points de contrôle (code, libellé, résultat "
        "CONFORME / ANOMALIE / NON_VERIFIABLE, localisation, commentaire). Ne calcule aucun "
        "verdict global."
    ),
    TypeDiagnostic.GAZ: (
        "Installation de gaz : liste TOUS les points de contrôle (code, libellé, résultat "
        "CONFORME / ANOMALIE / NON_VERIFIABLE, localisation, commentaire). Ne calcule aucun "
        "verdict global."
    ),
    TypeDiagnostic.TERMITES: (
        "État termites : presence_termites = la conclusion écrite (PRESENCE / ABSENCE)."
    ),
    TypeDiagnostic.ERP: (
        "État des risques et pollutions : liste chaque risque (code, libellé, exposition "
        "PRESENCE si le bien y est exposé, ABSENCE sinon), la zone de sismicité (1 à 5) et le "
        "potentiel radon (1 à 3) tels qu'écrits."
    ),
    TypeDiagnostic.CARREZ: (
        "Mesurage loi Carrez : surface_carrez = superficie privative (valeur + unité écrites), "
        "surface_hors_carrez = surfaces non prises en compte si elles sont indiquées."
    ),
}


def build_messages(texte: str, code: TypeDiagnostic, tentative: int = 0) -> list[dict[str, str]]:
    tdef = get_type(code)
    schema = json.dumps(json_schema_for(code), ensure_ascii=False)
    user = (
        f"Type de diagnostic détecté : {code.value} ({tdef.libelle}).\n"
        f"{TYPE_INSTRUCTIONS[code]}\n\n"
        f"Schéma JSON de la réponse :\n{schema}\n\n"
        f"Texte du rapport (les grilles sont rendues « cellule | cellule ») :\n"
        f"<<<\n{texte}\n>>>"
    )
    if tentative:
        user += (
            "\n\nUne tentative précédente a été rejetée (JSON invalide ou incohérent). "
            "Vérifie la conformité au schéma et recopie les valeurs exactement."
        )
    return [{"role": "system", "content": SYSTEM_PROMPT}, {"role": "user", "content": user}]
