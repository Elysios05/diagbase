"""Natural-language and expert queries API (SPEC §7). Role: Lecteur."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, Field
from sqlalchemy import Engine
from sqlalchemy.orm import Session

from diagbase.auth import CurrentUser, lecteur
from diagbase.config import get_settings
from diagbase.db import get_engine, get_session
from diagbase.models import Role
from diagbase.nlsql.dictionary import build_value_dictionary
from diagbase.nlsql.executor import Resultat
from diagbase.nlsql.expert import OPERATEURS, Filtre, Tri, column_type
from diagbase.nlsql.export import CSV_MEDIA_TYPE, XLSX_MEDIA_TYPE, to_csv, to_xlsx
from diagbase.nlsql.service import RejeuError, Reponse, ask, historique, rejouer, run_expert
from diagbase.nlsql.variantes import FiltreTexte
from diagbase.views import VIEW_COLUMNS, VIEW_NAME

router = APIRouter(prefix="/api/requetes", tags=["requetes"])


class VarianteIn(BaseModel):
    colonne: str
    valeur: str


class QuestionIn(BaseModel):
    question: str = Field(min_length=1, max_length=2000)
    # None = propose close spellings; [] = exactly what I wrote; list = widen to these.
    variantes_retenues: list[VarianteIn] | None = None


def _retenues(items: list[VarianteIn] | None) -> list[FiltreTexte] | None:
    if items is None:
        return None
    return [FiltreTexte(v.colonne, v.valeur) for v in items]


class ExpertIn(BaseModel):
    filtres: list[Filtre] = Field(default_factory=list)
    colonnes: list[str] | None = None
    tri: list[Tri] | None = None
    limite: int | None = Field(default=None, ge=1)


class ExportIn(BaseModel):
    question: str | None = Field(default=None, max_length=2000)
    variantes_retenues: list[VarianteIn] | None = None
    requete_id: int | None = None
    filtres: list[Filtre] | None = None
    colonnes: list[str] | None = None
    tri: list[Tri] | None = None
    limite: int | None = Field(default=None, ge=1)


def _engine(session: Session) -> Engine:
    bind = session.get_bind()
    return bind if isinstance(bind, Engine) else get_engine()


def _refus(rep: Reponse) -> JSONResponse:
    return JSONResponse(
        status_code=400,
        content={
            "detail": rep.motif,
            "motif": rep.motif,
            "sql": rep.sql,
            "reformulation": rep.reformulation,
            "source": rep.source,
        },
    )


def _payload(rep: Reponse) -> dict[str, Any]:
    assert rep.resultat is not None
    return rep.as_dict()


@router.post("/question", response_model=None)
def poser_question(
    body: QuestionIn,
    session: Session = Depends(get_session),
    user: CurrentUser = Depends(lecteur),
) -> dict[str, Any] | JSONResponse:
    rep = ask(
        session,
        _engine(session),
        body.question,
        user.login,
        get_settings(),
        variantes_retenues=_retenues(body.variantes_retenues),
    )
    return _payload(rep) if rep.ok else _refus(rep)


@router.post("/expert", response_model=None)
def requete_expert(
    body: ExpertIn,
    session: Session = Depends(get_session),
    user: CurrentUser = Depends(lecteur),
) -> dict[str, Any] | JSONResponse:
    rep = run_expert(
        session,
        _engine(session),
        body.filtres,
        user.login,
        get_settings(),
        colonnes=body.colonnes,
        tri=body.tri,
        limite=body.limite,
    )
    return _payload(rep) if rep.ok else _refus(rep)


@router.post("/export", response_model=None)
def exporter(
    body: ExportIn,
    format: Literal["csv", "xlsx"] = Query("csv"),
    session: Session = Depends(get_session),
    user: CurrentUser = Depends(lecteur),
) -> Response:
    settings = get_settings()
    if body.requete_id is not None:
        try:
            rep = rejouer(
                session,
                _engine(session),
                body.requete_id,
                user.login,
                user.has(Role.ADMIN),
                settings,
            )
        except RejeuError as exc:
            raise HTTPException(404, str(exc)) from exc
    elif body.question and body.question.strip():
        rep = ask(
            session,
            _engine(session),
            body.question,
            user.login,
            settings,
            variantes_retenues=_retenues(body.variantes_retenues),
        )
    elif body.filtres is not None:
        rep = run_expert(
            session,
            _engine(session),
            body.filtres,
            user.login,
            settings,
            colonnes=body.colonnes,
            tri=body.tri,
            limite=body.limite,
        )
    else:
        return JSONResponse(
            status_code=400,
            content={
                "detail": "Indiquez une question ou des filtres à exporter.",
                "motif": "Indiquez une question ou des filtres à exporter.",
            },
        )
    if not rep.ok:
        return _refus(rep)
    assert rep.resultat is not None
    resultat: Resultat = rep.resultat
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    provenance = {
        "question": rep.question,
        "reformulation": rep.reformulation,
        "sql": rep.sql,
        "source": rep.source,
        "variantes incluses": ", ".join(v["valeur"] for v in rep.variantes_appliquees) or "aucune",
        "exécutée le": rep.execute_le,
        "par": user.login,
        "lignes": resultat.nb_lignes,
        "tronqué": "oui" if resultat.tronque else "non",
        "lignes avec champs vides": resultat.completude.nb_lignes_incompletes,
    }
    if format == "xlsx":
        content, media = to_xlsx(resultat, provenance), XLSX_MEDIA_TYPE
    else:
        content, media = to_csv(resultat, provenance), CSV_MEDIA_TYPE
    filename = f"diagbase_requete_{stamp}.{format}"
    return Response(
        content=content,
        media_type=media,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/historique")
def lister_historique(
    limite: int = 50,
    session: Session = Depends(get_session),
    user: CurrentUser = Depends(lecteur),
) -> dict[str, Any]:
    return {"requetes": historique(session, user.login, user.has(Role.ADMIN), limite)}


@router.post("/{requete_id}/rejouer", response_model=None)
def rejouer_requete(
    requete_id: int,
    session: Session = Depends(get_session),
    user: CurrentUser = Depends(lecteur),
) -> dict[str, Any] | JSONResponse:
    try:
        rep = rejouer(
            session, _engine(session), requete_id, user.login, user.has(Role.ADMIN), get_settings()
        )
    except RejeuError as exc:
        raise HTTPException(404, str(exc)) from exc
    return _payload(rep) if rep.ok else _refus(rep)


@router.get("/schema")
def schema(
    session: Session = Depends(get_session),
    _u: CurrentUser = Depends(lecteur),
) -> dict[str, Any]:
    settings = get_settings()
    return {
        "vue": VIEW_NAME,
        "colonnes": [
            {"nom": nom, "description": desc, "type": column_type(nom)}
            for nom, desc in VIEW_COLUMNS.items()
        ],
        "operateurs": list(OPERATEURS),
        "limite_max": settings.sql_max_rows,
        "dictionnaire": build_value_dictionary(session),
    }
