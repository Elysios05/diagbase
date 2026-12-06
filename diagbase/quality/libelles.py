"""French labels for the technical field paths the quality engine can cite.

The engine and the explanation work on paths such as ``diagnostiqueur.raison_sociale``. Those are
kept as-is in the structured data (``champs``, ``champ``) so the API can still use them, but every
*text* shown to a reader goes through :func:`libelle_champ` (or :func:`humaniser` for text stored
before labels existed): "raison sociale du diagnostiqueur".

A test checks that every path the engine can cite has a label here.
"""

from __future__ import annotations

import re

LIBELLES_CHAMPS: dict[str, str] = {
    # Common block
    "date_visite": "date de visite",
    "date_rapport": "date du rapport",
    "synthese": "synthèse du rapport",
    "niveau_confiance": "niveau de confiance de l'extraction",
    "extrait_justificatif": "extrait justificatif",
    "alertes": "alertes de l'extraction",
    # Property
    "bien.adresse": "adresse du bien",
    "bien.code_postal": "code postal du bien",
    "bien.ville": "ville du bien",
    "bien.type_bien": "type de bien",
    "bien.annee_construction": "année de construction",
    "bien.surface": "surface habitable",
    "bien.lot": "numéro de lot",
    "bien.reference_cadastrale": "référence cadastrale",
    # Diagnostician
    "diagnostiqueur.raison_sociale": "raison sociale du diagnostiqueur",
    "diagnostiqueur.nom_operateur": "nom de l'opérateur",
    "diagnostiqueur.numero_certification": "numéro de certification du diagnostiqueur",
    "diagnostiqueur.organisme_certificateur": "organisme certificateur",
    # Results
    "resultat.classe_energie": "classe énergie",
    "resultat.classe_ges": "classe d'émissions de gaz à effet de serre",
    "resultat.consommation_energie": "consommation d'énergie",
    "resultat.emissions_ges": "émissions de gaz à effet de serre",
    "resultat.presence_amiante": "présence d'amiante",
    "resultat.materiaux": "matériaux repérés",
    "resultat.concentration_max": "concentration maximale en plomb",
    "resultat.nombre_unites_diagnostiquees": "nombre d'unités diagnostiquées",
    "resultat.presence_plomb": "présence de plomb",
    "resultat.points_controle": "points de contrôle",
    "resultat.presence_termites": "présence de termites",
    "resultat.risques": "risques recensés",
    "resultat.zone_sismicite": "zone de sismicité",
    "resultat.potentiel_radon": "potentiel radon",
    "resultat.surface_carrez": "surface Carrez",
    "resultat.surface_hors_carrez": "surface hors Carrez",
}

# Longest path first, so ``resultat.surface_hors_carrez`` is never cut by a shorter path.
_PATHS_BY_LENGTH = sorted(LIBELLES_CHAMPS, key=len, reverse=True)
_PATTERN = re.compile(
    r"(?<![\w.])(" + "|".join(re.escape(p) for p in _PATHS_BY_LENGTH) + r")(?![\w.\[])"
)


# Verdict of one item of a result list, cited as ``resultat.<list>[<key>].<verdict>`` (for
# instance ``resultat.points_controle[E01].resultat``). ``{cle}`` is the item key.
LIBELLES_VERDICTS_LISTES: dict[tuple[str, str], str] = {
    ("points_controle", "resultat"): "résultat du point de contrôle {cle}",
    ("materiaux", "resultat"): "résultat du matériau « {cle} »",
    ("risques", "exposition"): "exposition au risque {cle}",
}
_LIST_ITEM = r"resultat\.(?P<liste>\w+)\[(?P<cle>[^\]]*)\]\.(?P<verdict>\w+)"
_LIST_ITEM_PATH = re.compile(rf"^{_LIST_ITEM}$")
_LIST_ITEM_IN_TEXT = re.compile(rf"(?<![\w.]){_LIST_ITEM}(?![\w.])")

# Blocking error raised when the extraction could not read a verdict on a scan (issue #15).
LIBELLE_VERDICT_ILLISIBLE = "verdict illisible sur le scan, à lire sur le document : {champ}"


def libelle_champ(path: str) -> str:
    """Readable label of a field path; an unknown path is returned unchanged (never hidden)."""
    if path in LIBELLES_CHAMPS:
        return LIBELLES_CHAMPS[path]
    mo = _LIST_ITEM_PATH.match(path)
    if mo:
        modele = LIBELLES_VERDICTS_LISTES.get((mo["liste"], mo["verdict"]))
        if modele:
            return modele.format(cle=mo["cle"])
    return path


def libelles_champs(paths: list[str]) -> list[str]:
    return [libelle_champ(p) for p in paths]


def humaniser(text: str) -> str:
    """Replace every known technical path inside ``text`` by its label (idempotent)."""
    text = _LIST_ITEM_IN_TEXT.sub(lambda mo: libelle_champ(mo.group(0)), text)
    return _PATTERN.sub(lambda mo: LIBELLES_CHAMPS[mo.group(1)], text)
