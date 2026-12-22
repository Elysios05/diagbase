"""The assistant: route a question, then answer it **only** from a source.

* ``aide``: sections of the user guide, with a link to the section;
* ``documents``: passages of the reports (report, page, link to the zone);
* ``sql``: the existing question module (:func:`diagbase.nlsql.service.ask`), SQL shown.

Without an AI key the answer is the (up to) three best sources, highlighted. With a key the AI
writes a short answer from those sources; every kept sentence cites them (see ``redaction``).
No source → no answer: the assistant says it did not find the information.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any, Literal

from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from diagbase.assistant.guide import Section, chercher_sections
from diagbase.assistant.passages import FiltresPassages, PassageTrouve, RecherchePassages
from diagbase.assistant.redaction import (
    AUCUNE_REPONSE,
    Phrase,
    Redacteur,
    SourceNumerotee,
    phrases_citees,
)
from diagbase.assistant.routage import Routage, Route, router, sans_reference
from diagbase.assistant.texte import WORD_RE, extrait, racines
from diagbase.config import Settings
from diagbase.models import Rapport, Statut
from diagbase.nlsql.service import Reponse, ask

log = logging.getLogger(__name__)

NB_SOURCES = 3

PAS_DANS_DOCUMENTS = "Je ne trouve pas cette information dans les documents."
PAS_DANS_GUIDE = "Je ne trouve pas de réponse à cette question dans le guide utilisateur."
EXTRAITS_DOCUMENTS = "Voici les passages des documents les plus proches de votre question."
EXTRAITS_GUIDE = "Voici les sections du guide utilisateur les plus proches de votre question."
QUESTION_VIDE = "Posez une question."
REPLI_GUIDE = "Voici les sections du guide utilisateur les plus proches."
RAISON_REPLI = "rien trouvé dans les documents : recherche dans le guide utilisateur"

# Words that say *where* to look rather than *what*: not searched.
META = racines(
    "rapport rapports document documents dossier pdf passage passages extrait extraits "
    "citation observations guide outil diagbase utiliser parle question"
)


@dataclass
class SourceAssistant:
    numero: int
    type: Literal["guide", "passage"]
    titre: str
    extrait: str
    surlignes: list[tuple[int, int]]
    lien: str
    rapport_id: int | None = None
    page: int | None = None
    passage_id: int | None = None
    zones: list[dict[str, Any]] | None = None
    texte: str = ""


@dataclass
class ReponseAssistant:
    question: str
    route: Route
    raison: str
    # extraits = sources shown as such; redige = sentences written by the AI from them;
    # sql = answered by the question module.
    mode: Literal["extraits", "redige", "sql"]
    trouve: bool
    message: str
    sources: list[SourceAssistant] = field(default_factory=list)
    phrases: list[Phrase] = field(default_factory=list)
    phrases_retirees: int = 0
    requete: Reponse | None = None


def termes_recherche(question: str) -> str:
    """The words worth searching (report reference and « where to look » words removed)."""
    texte = sans_reference(question)
    kept = [w for w in WORD_RE.findall(texte) if racines(w) and not racines(w) <= META]
    return " ".join(kept)


def _lien_passage(p: PassageTrouve, statut: str | None, peut_reviser: bool) -> str:
    query = f"?page={p.page}&passage={p.passage_id}"
    if peut_reviser and statut == Statut.REVIEW_REQUIRED:
        return f"/revue/{p.rapport_id}{query}"
    return f"/rapports/{p.rapport_id}{query}"


def _statuts(session: Session | None, ids: set[int]) -> dict[int, str]:
    if session is None or not ids:
        return {}
    rows = session.execute(select(Rapport.id, Rapport.statut).where(Rapport.id.in_(ids)))
    return {rid: statut for rid, statut in rows}


def _sources_passages(
    session: Session | None, passages: list[PassageTrouve], peut_reviser: bool
) -> list[SourceAssistant]:
    statuts = _statuts(session, {p.rapport_id for p in passages})
    return [
        SourceAssistant(
            numero=i,
            type="passage",
            titre=f"Rapport n° {p.rapport_id}, page {p.page}",
            extrait=p.extrait,
            surlignes=list(p.surlignes),
            lien=_lien_passage(p, statuts.get(p.rapport_id), peut_reviser),
            rapport_id=p.rapport_id,
            page=p.page,
            passage_id=p.passage_id,
            zones=p.zones,
            texte=p.texte,
        )
        for i, p in enumerate(passages, start=1)
    ]


def _sources_guide(sections: list[Section], termes: str) -> list[SourceAssistant]:
    cherchees = racines(termes)
    out = []
    for i, found in enumerate(chercher_sections(sections, termes, NB_SOURCES), start=1):
        court, spans = extrait(found.paragraphe, cherchees)
        out.append(
            SourceAssistant(
                numero=i,
                type="guide",
                titre=" › ".join(found.section.chemin),
                extrait=court,
                surlignes=spans,
                lien=found.section.lien,
                texte=found.section.texte,
            )
        )
    return out


def _rediger(rep: ReponseAssistant, question: str, redacteur: Redacteur | None) -> ReponseAssistant:
    """With a key: keep only the cited sentences; on any problem, show the sources instead."""
    if redacteur is None or not rep.sources:
        return rep
    numerotees = [SourceNumerotee(s.numero, s.titre, s.texte or s.extrait) for s in rep.sources]
    try:
        texte = redacteur(question, numerotees)
    except Exception as e:  # provider down, bad key, timeout…: the sources stay shown
        log.warning("assistant: rédaction impossible (%s)", type(e).__name__)
        return rep
    if AUCUNE_REPONSE in texte:
        return rep
    phrases, retirees = phrases_citees(texte, len(rep.sources))
    rep.phrases_retirees = retirees
    if phrases:
        rep.mode = "redige"
        rep.phrases = phrases
        rep.message = " ".join(p.texte for p in phrases)
    return rep


def repondre(
    session: Session,
    engine: Engine,
    question: str,
    *,
    utilisateur: str,
    peut_reviser: bool,
    settings: Settings,
    recherche: RecherchePassages,
    sections: list[Section],
    redacteur: Redacteur | None = None,
    route: Route | None = None,
    domaine: str | None = None,
) -> ReponseAssistant:
    """Answer ``question``; ``route`` forces a route (the user corrected the routing).

    ``domaine`` is the domain of a SQL answer (real estate by default); the documents route
    searches the passages of every report, whatever its domain.
    """
    question = (question or "").strip()
    routage = router(question, domaine)
    if route is not None and route != routage.route:
        routage = Routage(route, "route choisie par l'utilisateur", routage.rapport_id)
    if not question:
        return ReponseAssistant(
            question, routage.route, routage.raison, "extraits", False, QUESTION_VIDE
        )

    if routage.route == "sql":
        requete = ask(session, engine, question, utilisateur, settings, domaine=domaine)
        message = (requete.reformulation if requete.ok else requete.motif) or ""
        return ReponseAssistant(
            question, "sql", routage.raison, "sql", requete.ok, message, requete=requete
        )

    termes = termes_recherche(question)
    if routage.route == "aide":
        sources = _sources_guide(sections, termes)
        vide, trouve = PAS_DANS_GUIDE, EXTRAITS_GUIDE
    else:
        filtres = FiltresPassages(rapport_id=routage.rapport_id)
        passages = recherche(session, termes, NB_SOURCES, filtres) if termes else []
        sources = _sources_passages(session, passages[:NB_SOURCES], peut_reviser)
        vide, trouve = PAS_DANS_DOCUMENTS, EXTRAITS_DOCUMENTS
        if routage.rapport_id is not None and not sources:
            vide = f"Je ne trouve pas cette information dans le rapport n° {routage.rapport_id}."
        if not sources and routage.repli:
            guide = _sources_guide(sections, termes)
            if guide:
                sources, trouve = guide, f"{PAS_DANS_DOCUMENTS} {REPLI_GUIDE}"
                routage = Routage("aide", RAISON_REPLI)
    rep = ReponseAssistant(
        question,
        routage.route,
        routage.raison,
        "extraits",
        bool(sources),
        trouve if sources else vide,
        sources=sources,
    )
    return _rediger(rep, question, redacteur)
