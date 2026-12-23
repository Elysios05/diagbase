"""Assistant API (issue #133): one question, routed to the guide, the documents, SQL, or SQL
then the documents kept by SQL (« combinee », issue #220).

Role: Lecteur (everything the assistant shows is readable by a reader). Links that open the
review screen are only given to a Relecteur or an Administrateur. Route entrusted to the
Questions team by the project lead.
"""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from diagbase.api.domaines import DESCRIPTION_FILTRE
from diagbase.api.pages import Zone
from diagbase.api.requetes import (
    RefusRequete,
    ReponseRequete,
    _engine,
    _payload,
    domaine_des_questions,
)
from diagbase.assistant.guide import Section, charger_guide
from diagbase.assistant.passages import RecherchePassages, RecherchePassagesBase
from diagbase.assistant.redaction import Redacteur, redacteur_configure
from diagbase.assistant.service import repondre
from diagbase.auth import CurrentUser, lecteur
from diagbase.config import get_settings
from diagbase.db import get_session
from diagbase.models import Rapport, Role
from diagbase.nlsql.choix import DomaineInconnu

router = APIRouter(prefix="/api/assistant", tags=["assistant"])

RouteNom = Literal["aide", "documents", "sql", "combinee"]


class QuestionAssistant(BaseModel):
    question: str = Field(min_length=1, max_length=2000)
    # Forces a route when the user says the assistant chose the wrong one.
    route: RouteNom | None = None
    # Domain chosen in the header: database questions are answered on its view (passages and
    # the guide are searched in every domain).
    domaine: str | None = Field(default=None, description=DESCRIPTION_FILTRE)


class SourceOut(BaseModel):
    """Where the answer comes from: a guide section or a passage of a report."""

    numero: int
    type: Literal["guide", "passage"]
    titre: str
    extrait: str
    # ``[debut, fin]`` offsets of the highlighted words in ``extrait``.
    surlignes: list[tuple[int, int]]
    lien: str
    rapport_id: int | None
    page: int | None
    passage_id: int | None
    # Boxes of the passage on the page, in PDF points (as ``Rapport.positions``): the screen
    # frames them on the page image (``/api/rapports/{id}/pages/{page}``).
    zones: list[Zone] | None
    # Passage only: the report's file name and detected diagnostic type (shown by the screen).
    fichier: str | None = None
    type_diagnostic: str | None = None
    # Combined answer: lines of the table (from 1) that come from the same document.
    lignes: list[int] = []


class PhraseOut(BaseModel):
    texte: str
    citations: list[int]
    # Combined answer: lines of the table cited (``[L2]``), from 1.
    lignes: list[int] = []


class ReponseAssistantOut(BaseModel):
    question: str
    route: RouteNom
    # Why this route was chosen, in French (shown to the user).
    raison: str
    mode: Literal["extraits", "redige", "sql"]
    trouve: bool
    message: str
    sources: list[SourceOut]
    phrases: list[PhraseOut]
    phrases_retirees: int
    # Routes ``sql`` and ``combinee``: the answer of ``/api/requetes/question`` (accepted) or
    # its refusal.
    requete: ReponseRequete | None
    refus: RefusRequete | None
    # Route ``combinee``: number of documents kept by the query (passages come from them only).
    nb_documents: int | None = None


# Dependencies, replaced in the tests.
def get_recherche_passages(user: CurrentUser = Depends(lecteur)) -> RecherchePassages:
    # The role is checked again by the search itself (server side).
    return RecherchePassagesBase(user.role)


def get_sections_guide() -> list[Section]:
    return charger_guide()


def get_redacteur() -> Redacteur | None:
    return redacteur_configure(get_settings())


@router.post("", response_model=ReponseAssistantOut)
def poser_question(
    body: QuestionAssistant,
    session: Session = Depends(get_session),
    user: CurrentUser = Depends(lecteur),
    recherche: RecherchePassages = Depends(get_recherche_passages),
    sections: list[Section] = Depends(get_sections_guide),
    redacteur: Redacteur | None = Depends(get_redacteur),
) -> ReponseAssistantOut:
    domaine = domaine_des_questions(body.domaine)
    try:
        rep = repondre(
            session,
            _engine(session),
            body.question,
            utilisateur=user.login,
            peut_reviser=user.has(Role.RELECTEUR),
            settings=get_settings(),
            recherche=recherche,
            sections=sections,
            redacteur=redacteur,
            route=body.route,
            domaine=domaine,
        )
    except DomaineInconnu as exc:
        raise HTTPException(400, str(exc)) from exc
    requete = refus = None
    if rep.requete is not None:
        if rep.requete.ok:
            requete = _payload(rep.requete)
        else:
            refus = RefusRequete(
                detail=rep.requete.motif or "",
                motif=rep.requete.motif or "",
                sql=rep.requete.sql,
                reformulation=rep.requete.reformulation,
                source=rep.requete.source,
            )
    rapports = _fichiers_et_types(session, {s.rapport_id for s in rep.sources if s.rapport_id})
    return ReponseAssistantOut(
        question=rep.question,
        route=rep.route,
        raison=rep.raison,
        mode=rep.mode,
        trouve=rep.trouve,
        message=rep.message,
        sources=[
            SourceOut(
                numero=s.numero,
                type=s.type,
                titre=s.titre,
                extrait=s.extrait,
                surlignes=s.surlignes,
                lien=s.lien,
                rapport_id=s.rapport_id,
                page=s.page,
                passage_id=s.passage_id,
                zones=[Zone.model_validate(z) for z in s.zones] if s.zones else None,
                fichier=rapports.get(s.rapport_id or 0, (None, None))[0],
                type_diagnostic=rapports.get(s.rapport_id or 0, (None, None))[1],
                lignes=s.lignes,
            )
            for s in rep.sources
        ],
        phrases=[
            PhraseOut(texte=p.texte, citations=p.citations, lignes=p.lignes) for p in rep.phrases
        ],
        phrases_retirees=rep.phrases_retirees,
        requete=requete,
        refus=refus,
        nb_documents=rep.nb_documents,
    )


def _fichiers_et_types(session: Session, ids: set[int]) -> dict[int, tuple[str, str | None]]:
    """File name and detected type of the cited reports, in one query."""
    if not ids:
        return {}
    rows = session.execute(
        select(Rapport.id, Rapport.fichier_source, Rapport.type_detecte).where(Rapport.id.in_(ids))
    )
    return {rid: (fichier, type_) for rid, fichier, type_ in rows}
