"""French labels for the technical field paths the quality engine can cite.

The engine and the explanation work on paths such as ``diagnostiqueur.raison_sociale``. Those are
kept as-is in the structured data (``champs``, ``champ``) so the API can still use them, but every
*text* shown to a reader goes through :func:`libelle_champ` (or :func:`humaniser` for text stored
before labels existed): "raison sociale du diagnostiqueur".

The labels of the paths belong to each domain (real estate: ``domaines/immobilier/controle.py``);
a test checks that every path the engine can cite has one.
"""

from __future__ import annotations

import re
from functools import cache


@cache
def field_labels() -> dict[str, str]:
    """Labels of the field paths of every domain (``QualitySpec.field_labels``).

    Read from the registry on first use, never when this module is loaded."""
    from diagbase.domaines import DOMAINES

    return {
        path: label for d in DOMAINES.values() for path, label in d.quality.field_labels.items()
    }


@cache
def _pattern() -> re.Pattern[str]:
    # Longest path first, so ``resultat.surface_hors_carrez`` is never cut by a shorter path.
    paths_by_length = sorted(field_labels(), key=len, reverse=True)
    return re.compile(
        r"(?<![\w.])(" + "|".join(re.escape(p) for p in paths_by_length) + r")(?![\w.\[])"
    )


# Verdict of one item of a result list, cited as ``resultat.<list>[<key>].<verdict>`` (for
# instance ``resultat.points_controle[E01].resultat``). ``{cle}`` is the item key.
LIBELLES_VERDICTS_LISTES: dict[tuple[str, str], str] = {
    ("points_controle", "resultat"): "résultat du point de contrôle {cle}",
    ("materiaux", "resultat"): "résultat du matériau « {cle} »",
    ("risques", "exposition"): "exposition au risque {cle}",
    ("defaillances", "gravite"): "gravité de la défaillance {cle}",
}
_LIST_ITEM = r"resultat\.(?P<liste>\w+)\[(?P<cle>[^\]]*)\]\.(?P<verdict>\w+)"
_LIST_ITEM_PATH = re.compile(rf"^{_LIST_ITEM}$")
_LIST_ITEM_IN_TEXT = re.compile(rf"(?<![\w.]){_LIST_ITEM}(?![\w.])")

# Blocking error raised when the extraction could not read a verdict on a scan (issue #15).
LIBELLE_VERDICT_ILLISIBLE = "verdict illisible sur le scan, à lire sur le document : {champ}"
# Double reading (issue #217): the two readings of a critical field differ.
LIBELLE_LECTURES_DESACCORD = (
    "deux lectures en désaccord, à lire sur le document : {champ} "
    "(1re lecture « {premiere} », 2de lecture « {seconde} »)"
)


def libelle_champ(path: str) -> str:
    """Readable label of a field path; an unknown path is returned unchanged (never hidden)."""
    labels = field_labels()
    if path in labels:
        return labels[path]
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
    labels = field_labels()
    return _pattern().sub(lambda mo: labels[mo.group(1)], text)
