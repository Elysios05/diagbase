"""CSV / Excel export of the lists of the screens (issue #215): follow-up and review queue.

The files are written by the same functions as the answers to a question
(:mod:`diagbase.nlsql.export`): CSV in UTF-8 with BOM and ``;`` separator (opens directly in a
French Excel), formulas neutralised, a ``Provenance`` part saying what was exported, by whom and
when. Values are written as shown on screen: French labels, dates ``dd/mm/yyyy hh:mm``.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from fastapi import Response

from diagbase.domaines import DOMAINES, all_types
from diagbase.models import Statut
from diagbase.nlsql.executor import Completude, Resultat
from diagbase.nlsql.export import CSV_MEDIA_TYPE, XLSX_MEDIA_TYPE, to_csv, to_xlsx
from diagbase.pipeline.depot import LIBELLES_STATUT

FormatExport = Literal["csv", "xlsx"]

# OpenAPI description of the file answer, shared by the export routes.
REPONSE_FICHIER: dict[int | str, dict[str, Any]] = {
    200: {
        "description": "Fichier CSV ou XLSX (avec sa provenance)",
        "content": {CSV_MEDIA_TYPE: {}, XLSX_MEDIA_TYPE: {}},
    }
}

# Most rows one export of a list writes (the screens show 100; the file may hold more).
MAX_LIGNES_EXPORT = 10_000


def date_fr(iso: str | None) -> str:
    """``2026-12-23T10:05:00`` → ``23/12/2026 10:05`` (empty when absent)."""
    if not iso:
        return ""
    try:
        return datetime.fromisoformat(iso).strftime("%d/%m/%Y %H:%M")
    except ValueError:
        return iso


def libelle_statut(statut: str) -> str:
    try:
        return LIBELLES_STATUT[Statut(statut)]
    except ValueError:
        return statut


def libelle_type(code: str | None) -> str:
    if not code:
        return ""
    t = all_types().get(code)
    return t.libelle if t is not None else code


def libelle_domaine(code: str | None) -> str:
    if not code:
        return ""
    d = DOMAINES.get(code)
    return d.libelle if d is not None else code


def fichier(
    colonnes: list[str],
    lignes: list[list[Any]],
    format: FormatExport,
    nom: str,
    provenance: dict[str, Any],
    tronque: bool = False,
) -> Response:
    """The rows as a downloadable CSV or XLSX file named ``diagbase_<nom>_<date>.<format>``."""
    resultat = Resultat(
        colonnes=colonnes,
        lignes=lignes,
        nb_lignes=len(lignes),
        tronque=tronque,
        completude=Completude(),
    )
    provenance = {
        **provenance,
        "exporté le": datetime.now().strftime("%d/%m/%Y %H:%M"),
        "lignes": len(lignes),
        "tronqué": f"oui (limite de {MAX_LIGNES_EXPORT} lignes)" if tronque else "non",
    }
    if format == "xlsx":
        content, media = to_xlsx(resultat, provenance), XLSX_MEDIA_TYPE
    else:
        content, media = to_csv(resultat, provenance), CSV_MEDIA_TYPE
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    return Response(
        content=content,
        media_type=media,
        headers={"Content-Disposition": f'attachment; filename="diagbase_{nom}_{stamp}.{format}"'},
    )
