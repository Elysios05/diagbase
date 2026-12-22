"""French headings of result columns (issue #24).

The headings of a domain's view columns are written by hand in the domain
(``domaines/<code>/colonnes.py``, read through the registry); a column computed by a query
(``COUNT(*) AS nb``…) gets a readable fallback.
"""

from __future__ import annotations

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


def libelle_colonne(nom: str, domaine: str | None = None) -> str:
    """French heading of a result column: hand-written for the view, readable otherwise.

    ``domaine``: the domain whose headings are read first (the same column name, « numero »,
    has another meaning in another domain); then every domain in registry order."""
    from diagbase.domaines import DOMAINES

    if domaine is not None and domaine in DOMAINES and nom in DOMAINES[domaine].column_labels:
        return DOMAINES[domaine].column_labels[nom]
    for domain in DOMAINES.values():
        if nom in domain.column_labels:
            return domain.column_labels[nom]
    cle = nom.strip().lower()
    if cle in _LIBELLES_CALCULES:
        return _LIBELLES_CALCULES[cle]
    if cle.startswith("nb_"):
        return "Nombre de " + cle[3:].replace("_", " ")
    texte = nom.replace("_", " ").strip()
    return texte[:1].upper() + texte[1:] if texte else "Colonne sans nom"
