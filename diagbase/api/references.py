"""Administration of the reference learnt in review (issue #219).

List the registries of every domain with their learnt entries, correct or remove a learnt
entry (a loaded one comes from the CSV file: refused), export a registry as CSV in the format
of its file. Administrator only, checked on every route.
"""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel
from sqlalchemy.orm import Session

from diagbase.auth import CurrentUser, admin
from diagbase.db import get_session
from diagbase.review import reference_apprise as ra

router = APIRouter(prefix="/api/admin/references", tags=["exploitation"])


class EntreeReference(BaseModel):
    """One learnt entry: its values in the CSV format, and where it comes from."""

    id: int
    valeurs: dict[str, str]
    provenance: Literal["chargee", "apprise"]
    appris_le: str | None
    appris_par: str | None
    appris_rapport_id: int | None


class RegistreReference(BaseModel):
    domaine: str
    code: str  # "diagnostiqueur", "bien", "fournisseur", "centre", "bailleur"
    titre: str
    fichier: str  # CSV file of the loaded registry
    colonnes: list[str]
    cle: str
    # officiel: rows loaded from the CSV file (learnt rows ignored); appris: learnt rows only;
    # vide: nothing to check against (« non vérifié contre un registre »).
    etat: Literal["officiel", "appris", "vide"]
    nb_chargees: int
    nb_apprises: int
    apprises: list[EntreeReference]


class ListeReferences(BaseModel):
    registres: list[RegistreReference]


class CorrectionReference(BaseModel):
    """New values of a learnt entry, in the CSV format; missing columns stay unchanged."""

    valeurs: dict[str, str | None]


class ReferenceRetiree(BaseModel):
    statut: str


def _refus(exc: ra.ReferenceApprise | ValueError) -> HTTPException:
    status = 404 if isinstance(exc, ra.EntreeIntrouvable) else 409
    if not isinstance(exc, ra.ReferenceApprise):
        status = 422  # a value of the CSV format that does not parse
    return HTTPException(status, str(exc))


@router.get("")
def lister(
    domaine: str | None = None,
    session: Session = Depends(get_session),
    _u: CurrentUser = Depends(admin),
) -> ListeReferences:
    return ListeReferences.model_validate({"registres": ra.lister(session, domaine)})


@router.put(
    "/{code}/{entree_id}",
    responses={404: {"description": "Introuvable"}, 409: {"description": "Refusé"}},
)
def corriger(
    code: str,
    entree_id: int,
    body: CorrectionReference,
    session: Session = Depends(get_session),
    user: CurrentUser = Depends(admin),
) -> EntreeReference:
    try:
        row = ra.corriger(session, code, entree_id, body.valeurs, user.login)
    except ValueError as exc:  # ReferenceApprise is a ValueError too
        raise _refus(exc) from None
    session.commit()
    return EntreeReference.model_validate(row)


@router.delete(
    "/{code}/{entree_id}",
    responses={404: {"description": "Introuvable"}, 409: {"description": "Refusé"}},
)
def retirer(
    code: str,
    entree_id: int,
    session: Session = Depends(get_session),
    user: CurrentUser = Depends(admin),
) -> ReferenceRetiree:
    try:
        ra.retirer(session, code, entree_id, user.login)
    except ValueError as exc:
        raise _refus(exc) from None
    session.commit()
    return ReferenceRetiree(statut="retirée")


@router.get("/{code}/export.csv", responses={404: {"description": "Registre inconnu"}})
def exporter(
    code: str,
    apprises_seulement: bool = False,
    session: Session = Depends(get_session),
    _u: CurrentUser = Depends(admin),
) -> Response:
    try:
        spec = ra.registre(code).spec
        contenu = ra.exporter_csv(session, code, apprises_seulement)
    except ra.ReferenceApprise as exc:
        raise _refus(exc) from None
    nom = spec.fichier if not apprises_seulement else spec.fichier.replace(".csv", "-appris.csv")
    return Response(
        contenu,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{nom}"'},
    )
