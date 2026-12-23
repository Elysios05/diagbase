"""The assistant: route a question, then answer it **only** from a source.

* ``aide``: sections of the user guide, with a link to the section;
* ``documents``: passages of the reports (report, page, link to the zone);
* ``sql``: the existing question module (:func:`diagbase.nlsql.service.ask`), SQL shown;
* ``combinee``: SQL first, then the passages of the documents behind the table only, and an
  answer written from both (issue #220, see ``combinee``).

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

from diagbase.assistant import combinee
from diagbase.assistant.guide import Section, chercher_sections
from diagbase.assistant.passages import FiltresPassages, PassageTrouve, RecherchePassages
from diagbase.assistant.redaction import (
    AUCUNE_REPONSE,
    Phrase,
    Redacteur,
    SourceNumerotee,
    TableauNumerote,
    phrases_citees,
)
from diagbase.assistant.routage import Routage, Route, router
from diagbase.assistant.texte import extrait, racines, termes_recherche
from diagbase.config import Settings
from diagbase.models import Rapport, Statut
from diagbase.nlsql.choix import domaine_questions
from diagbase.nlsql.service import Reponse, ask

__all__ = ["ReponseAssistant", "SourceAssistant", "repondre", "termes_recherche"]

log = logging.getLogger(__name__)

NB_SOURCES = 3

PAS_DANS_DOCUMENTS = "Je ne trouve pas cette information dans les documents."
PAS_DANS_GUIDE = "Je ne trouve pas de réponse à cette question dans le guide utilisateur."
EXTRAITS_DOCUMENTS = "Voici les passages des documents les plus proches de votre question."
EXTRAITS_GUIDE = "Voici les sections du guide utilisateur les plus proches de votre question."
QUESTION_VIDE = "Posez une question."
REPLI_GUIDE = "Voici les sections du guide utilisateur les plus proches."
RAISON_REPLI = "rien trouvé dans les documents : recherche dans le guide utilisateur"
# Combined answer (#220).
COMBINEE_TROUVE = (
    "Voici le tableau des documents retenus et les passages de leur texte les plus proches de "
    "votre question."
)
COMBINEE_AUCUN_DOCUMENT = (
    "Aucun document ne correspond à ces critères : rien à chercher dans leur texte."
)
COMBINEE_SANS_LIEN = (
    "Je ne peux pas relier ce résultat à des documents précis : voici le tableau seul."
)
COMBINEE_SANS_TERMES = "Précisez ce que vous cherchez dans le texte des documents retenus."
# Lines of the table sent to the AI (the screen shows them all).
MAX_LIGNES_IA = 20


def combinee_pas_trouve(nb_documents: int) -> str:
    if nb_documents == 1:
        return "Je ne trouve pas cette information dans le texte du document retenu."
    return f"Je ne trouve pas cette information dans le texte des {nb_documents} documents retenus."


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
    # Combined answer: the lines of the table that come from the same document.
    lignes: list[int] = field(default_factory=list)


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
    # Combined answer: how many documents the SQL kept (the passages come from them only).
    nb_documents: int | None = None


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


def _titre_ia(s: SourceAssistant) -> str:
    if not s.lignes:
        return s.titre
    lignes = ", ".join(f"L{n}" for n in s.lignes)
    return f"{s.titre} (document des lignes {lignes} du tableau)"


def _tableau_ia(requete: Reponse | None) -> TableauNumerote | None:
    if requete is None or requete.resultat is None:
        return None
    r = requete.resultat
    return TableauNumerote(r.colonnes, [list(x) for x in r.lignes[:MAX_LIGNES_IA]], r.nb_lignes)


def _rediger(rep: ReponseAssistant, question: str, redacteur: Redacteur | None) -> ReponseAssistant:
    """With a key: keep only the cited sentences; on any problem, show the sources instead."""
    if redacteur is None or not rep.sources:
        return rep
    numerotees = [
        SourceNumerotee(s.numero, _titre_ia(s), s.texte or s.extrait) for s in rep.sources
    ]
    tableau = _tableau_ia(rep.requete) if rep.route == "combinee" else None
    try:
        if tableau is None:
            texte = redacteur(question, numerotees)
        else:
            texte = redacteur(question, numerotees, tableau)
    except Exception as e:  # provider down, bad key, timeout…: the sources stay shown
        log.warning("assistant: rédaction impossible (%s)", type(e).__name__)
        return rep
    if AUCUNE_REPONSE in texte:
        return rep
    nb_lignes = len(tableau.lignes) if tableau is not None else 0
    phrases, retirees = phrases_citees(texte, len(rep.sources), nb_lignes)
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

    if routage.route == "combinee":
        return _repondre_combinee(
            session, engine, question, routage, utilisateur, peut_reviser, settings, recherche,
            redacteur, domaine,
        )  # fmt: skip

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


def _repondre_combinee(
    session: Session,
    engine: Engine,
    question: str,
    routage: Routage,
    utilisateur: str,
    peut_reviser: bool,
    settings: Settings,
    recherche: RecherchePassages,
    redacteur: Redacteur | None,
    domaine: str | None,
) -> ReponseAssistant:
    """SQL first (guard, read-only), then the passages of the documents behind the table."""
    requete = ask(session, engine, question, utilisateur, settings, domaine=domaine)

    def reponse(trouve: bool, message: str, **champs: Any) -> ReponseAssistant:
        return ReponseAssistant(
            question, "combinee", routage.raison, "extraits", trouve, message,
            requete=requete, **champs,
        )  # fmt: skip

    if not requete.ok or requete.resultat is None or requete.sql is None:
        return reponse(False, requete.motif or "")
    res = requete.resultat
    view = domaine_questions(domaine).view.name
    retenus = combinee.documents_retenus(
        engine, settings, requete.sql, view, res.colonnes, res.lignes
    )
    if retenus is None:
        return reponse(False, COMBINEE_SANS_LIEN)
    nb = len(retenus.rapport_ids)
    if not nb:
        return reponse(False, COMBINEE_AUCUN_DOCUMENT, nb_documents=0)
    termes = combinee.termes_contenu(question, domaine, requete.sql)
    if not termes:
        return reponse(False, COMBINEE_SANS_TERMES, nb_documents=nb)
    filtres = FiltresPassages(rapport_ids=tuple(retenus.rapport_ids))
    trouves = recherche(session, termes, combinee.CANDIDATS, filtres)
    passages = combinee.diversifier(trouves, combinee.NB_PASSAGES)
    sources = _sources_passages(session, passages, peut_reviser)
    for s in sources:
        s.lignes = list(retenus.lignes.get(s.rapport_id or 0, []))
    if not sources:
        return reponse(False, combinee_pas_trouve(nb), nb_documents=nb)
    rep = reponse(True, COMBINEE_TROUVE, sources=sources, nb_documents=nb)
    return _rediger(rep, question, redacteur)
