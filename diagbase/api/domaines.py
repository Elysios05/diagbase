"""Domains of documents (docs/domaines.md §3.3, P3-1a). Role: Lecteur.

- ``GET /api/domaines``: every registered domain (code, label, document types) with its report
  counts, for the global domain selector of the header (decision of Alexandre, §5).
- :data:`FiltreDomaine`: the optional ``domaine`` query parameter shared by the reports list,
  the review queue and triage, the dashboard and the questions. Without it, a route behaves
  exactly as before; an unknown code is refused with a French message (400).

A report belongs to a domain once ``rapports.domaine`` is set (at deposit when the domain is
chosen, otherwise when its type is detected). Until then it only appears under « Tous ».
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from diagbase import models as m
from diagbase.auth import CurrentUser, lecteur
from diagbase.db import get_session
from diagbase.domaines import DOMAINES

router = APIRouter(prefix="/api/domaines", tags=["domaines"])

DESCRIPTION_FILTRE = "Code du domaine (facultatif ; sans lui, tous les domaines)."


def domaine_connu(domaine: str | None) -> str | None:
    """``domaine`` if it is a registered domain, ``None`` if absent or empty; else 400."""
    if not domaine:
        return None
    if domaine not in DOMAINES:
        connus = ", ".join(DOMAINES)
        raise HTTPException(400, f"Domaine inconnu : « {domaine} » (domaines connus : {connus}).")
    return domaine


def filtre_domaine(
    domaine: str | None = Query(None, description=DESCRIPTION_FILTRE),
) -> str | None:
    return domaine_connu(domaine)


# Route parameter: ``domaine: FiltreDomaine`` adds the checked ``?domaine=`` query parameter.
FiltreDomaine = Annotated[str | None, Depends(filtre_domaine)]


class TypeDocumentInfo(BaseModel):
    """A document type of a domain (labels used by badges, filters and reclassification)."""

    code: str
    libelle: str
    libelle_court: str
    archetype: str  # "binaire" | "valeur" | "composite"


class DomaineInfo(BaseModel):
    """One domain, its document types and its reports counted by status (zeros included)."""

    code: str
    libelle: str
    types: list[TypeDocumentInfo]
    nb_rapports: int
    compteurs: dict[m.Statut, int]


class ListeDomaines(BaseModel):
    """Every domain in registry order (real estate first).

    ``nb_rapports`` counts every report (« Tous ») ; ``sans_domaine`` those whose domain is not
    known yet (deposited without a domain and not extracted yet): they only appear in « Tous »."""

    domaines: list[DomaineInfo]
    nb_rapports: int
    sans_domaine: int


@router.get("")
def lister_domaines(
    session: Session = Depends(get_session), _u: CurrentUser = Depends(lecteur)
) -> ListeDomaines:
    counts: dict[str | None, dict[str, int]] = {}
    for domaine, statut, n in session.execute(
        select(m.Rapport.domaine, m.Rapport.statut, func.count()).group_by(
            m.Rapport.domaine, m.Rapport.statut
        )
    ).all():
        counts.setdefault(domaine, {})[statut] = int(n)
    domaines = []
    for d in DOMAINES.values():
        par_statut = counts.get(d.code, {})
        domaines.append(
            DomaineInfo(
                code=d.code,
                libelle=d.libelle,
                types=[
                    TypeDocumentInfo(
                        code=t.code,
                        libelle=t.libelle,
                        libelle_court=t.libelle_court,
                        archetype=str(t.archetype.value),
                    )
                    for t in d.types
                ],
                nb_rapports=sum(par_statut.values()),
                compteurs={s: par_statut.get(s.value, 0) for s in m.Statut},
            )
        )
    return ListeDomaines(
        domaines=domaines,
        nb_rapports=sum(n for par_statut in counts.values() for n in par_statut.values()),
        sans_domaine=sum(counts.get(None, {}).values()),
    )
