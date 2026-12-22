"""Natural-language and expert queries API (SPEC §7). Role: Lecteur.

An anonymous visitor (not logged in) has no history (issue #135): every visitor shares the login
"anonyme", so their queries are not kept, the history is empty and nothing can be replayed or
exported by its number. They still ask, filter and export (the export runs the query again from
the question or the filters).
"""

from __future__ import annotations

import time
from datetime import datetime
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, Field
from sqlalchemy import Engine
from sqlalchemy.orm import Session

from diagbase.api.colonnes import libelle_colonne
from diagbase.api.domaines import DESCRIPTION_FILTRE, FiltreDomaine, domaine_connu
from diagbase.auth import CurrentUser, lecteur
from diagbase.config import get_settings
from diagbase.db import get_engine, get_session
from diagbase.domaines import get_domain
from diagbase.models import Role
from diagbase.nlsql.choix import DomaineInconnu
from diagbase.nlsql.dictionary import build_value_dictionary
from diagbase.nlsql.executor import Resultat
from diagbase.nlsql.expert import OPERATEURS, Filtre, Tri, column_type
from diagbase.nlsql.export import CSV_MEDIA_TYPE, XLSX_MEDIA_TYPE, to_csv, to_xlsx
from diagbase.nlsql.service import RejeuError, Reponse, ask, historique, rejouer, run_expert
from diagbase.nlsql.suggestions import Suggestion, suggerer
from diagbase.nlsql.variantes import FiltreTexte

router = APIRouter(prefix="/api/requetes", tags=["requetes"])


class VarianteIn(BaseModel):
    colonne: str
    valeur: str


class QuestionIn(BaseModel):
    question: str = Field(min_length=1, max_length=2000)
    # None = propose close spellings; [] = exactly what I wrote; list = widen to these.
    variantes_retenues: list[VarianteIn] | None = None
    domaine: str | None = Field(default=None, description=DESCRIPTION_FILTRE)


def _retenues(items: list[VarianteIn] | None) -> list[FiltreTexte] | None:
    if items is None:
        return None
    return [FiltreTexte(v.colonne, v.valeur) for v in items]


class ExpertIn(BaseModel):
    filtres: list[Filtre] = Field(default_factory=list)
    colonnes: list[str] | None = None
    tri: list[Tri] | None = None
    limite: int | None = Field(default=None, ge=1)
    domaine: str | None = Field(default=None, description=DESCRIPTION_FILTRE)


class ExportIn(BaseModel):
    question: str | None = Field(default=None, max_length=2000)
    variantes_retenues: list[VarianteIn] | None = None
    requete_id: int | None = None
    filtres: list[Filtre] | None = None
    colonnes: list[str] | None = None
    tri: list[Tri] | None = None
    limite: int | None = Field(default=None, ge=1)
    domaine: str | None = Field(default=None, description=DESCRIPTION_FILTRE)


# --- Response models (typed for the React screen; the JSON is the one of ``Reponse``) ------

Cellule = str | int | float | bool | None


class DetailColonne(BaseModel):
    """Empty values of one column, over the rows returned (the truncated page if ``tronque``)."""

    colonne: str
    nb_vides: int
    nb_lignes: int
    pourcentage: float


class Completude(BaseModel):
    """Rows with at least one empty field, and the columns concerned."""

    nb_lignes_incompletes: int
    colonnes_avec_vides: list[str]
    detail_colonnes: list[DetailColonne]


class VarianteProposee(BaseModel):
    """Another spelling found in the base for a text filter; never applied silently."""

    colonne: str
    ecrit: str
    valeur: str
    nb_lignes: int | None
    incluse_par_defaut: bool


class VarianteAppliquee(BaseModel):
    colonne: str
    valeur: str


class ValeursProches(BaseModel):
    """For an empty result: existing values close to what was written."""

    colonne: str
    valeur: str
    proches: list[str]


class ReponseRequete(BaseModel):
    """An accepted query: what was understood, the SQL run, the rows and their completeness."""

    ok: bool
    sql: str | None
    reformulation: str | None
    source: str
    colonnes: list[str]
    # French heading of every column above, and of the columns cited in ``completude``.
    libelles: dict[str, str]
    lignes: list[list[Cellule]]
    nb_lignes: int
    tronque: bool
    completude: Completude
    question: str | None
    variantes: list[VarianteProposee]
    variantes_appliquees: list[VarianteAppliquee]
    valeurs_proches: list[ValeursProches]
    dictionnaire_genere_le: str | None
    requete_id: int | None
    execute_le: str | None


class RefusRequete(BaseModel):
    """A refused query (status 400): the reason in French, and the SQL if there was one."""

    detail: str
    motif: str
    sql: str | None = None
    reformulation: str | None = None
    source: str | None = None


class EntreeHistorique(BaseModel):
    id: int
    horodatage: str
    utilisateur: str
    question: str | None
    sql: str | None
    accepte: bool
    motif_refus: str | None
    nb_lignes: int | None


class Historique(BaseModel):
    """The user's last queries (every user's for an administrator), newest first."""

    requetes: list[EntreeHistorique]


class ColonneVue(BaseModel):
    nom: str
    libelle: str
    description: str
    type: Literal["nombre", "booleen", "date", "texte"]


class Dictionnaire(BaseModel):
    """Real values of the view, given to the AI (and useful to suggest filter values)."""

    valeurs: dict[str, list[str]]
    dates: dict[str, str | None]
    nb_diagnostics: int
    tronque: list[str]
    genere_le: str


class SchemaRequetes(BaseModel):
    """What can be queried: the view, its columns, the expert operators, the row limit."""

    vue: str
    colonnes: list[ColonneVue]
    operateurs: list[str]
    max_filtres: int
    limite_max: int
    dictionnaire: Dictionnaire
    # A few example questions of the domain (the screen shows them under the question field).
    exemples: list[str]


class SuggestionOut(BaseModel):
    """One proposal while typing; choosing it puts ``remplacement`` in the question field."""

    type: Literal["valeur", "alias", "question"]
    texte: str
    colonne: str | None
    remplacement: str


class Suggestions(BaseModel):
    suggestions: list[SuggestionOut]


REFUS: dict[int | str, dict[str, Any]] = {
    400: {"model": RefusRequete, "description": "Requête refusée (motif en français)"}
}


# Example questions given by ``/schema`` (those with a ``{ville}`` placeholder are left out).
NB_EXEMPLES = 4

# Expert mode: at most this many filter lines (the screen offers no more, decision of 9 Dec).
MAX_FILTRES = 6
TROP_DE_FILTRES = f"{MAX_FILTRES} filtres au plus : retirez-en avant de relancer."


def _trop_de_filtres(filtres: list[Filtre] | None) -> JSONResponse | None:
    if filtres is None or len(filtres) <= MAX_FILTRES:
        return None
    return JSONResponse(
        status_code=400, content={"detail": TROP_DE_FILTRES, "motif": TROP_DE_FILTRES}
    )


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


SANS_HISTORIQUE = (
    "Connectez-vous pour retrouver et rejouer vos requêtes : un visiteur n'a pas d'historique."
)


def _payload(rep: Reponse) -> ReponseRequete:
    assert rep.resultat is not None
    data = rep.as_dict()
    noms = [*data["colonnes"], *data["completude"]["colonnes_avec_vides"]]
    noms += [d["colonne"] for d in data["completude"]["detail_colonnes"]]
    noms += [v["colonne"] for v in [*data["variantes"], *data["valeurs_proches"]]]
    # Headings of the domain asked first (« numero » is not the same column everywhere).
    data["libelles"] = {nom: libelle_colonne(nom, rep.domaine) for nom in noms}
    return ReponseRequete.model_validate(data)


def _ask(
    session: Session,
    question: str,
    user: CurrentUser,
    variantes: list[VarianteIn] | None,
    domaine: str | None,
) -> Reponse:
    """``nlsql.service.ask`` on the domain asked (``None`` = real estate); unknown -> 400."""
    try:
        return ask(
            session,
            _engine(session),
            question,
            user.login,
            get_settings(),
            variantes_retenues=_retenues(variantes),
            journaliser=user.authentifie,
            domaine=domaine,
        )
    except DomaineInconnu as exc:
        raise HTTPException(400, str(exc)) from exc


# Expert mode builds its SQL on the real estate view only (#204 « reste à faire »).
EXPERT_IMMOBILIER_SEUL = "Le mode expert ne couvre pour l'instant que les diagnostics immobiliers."


def _expert_possible(domaine: str | None) -> JSONResponse | None:
    if domaine is None or domaine == QUESTIONS_DOMAIN:
        return None
    return JSONResponse(
        status_code=400,
        content={"detail": EXPERT_IMMOBILIER_SEUL, "motif": EXPERT_IMMOBILIER_SEUL},
    )


@router.post("/question", response_model=ReponseRequete, responses=REFUS)
def poser_question(
    body: QuestionIn,
    session: Session = Depends(get_session),
    user: CurrentUser = Depends(lecteur),
) -> ReponseRequete | JSONResponse:
    domaine = domaine_des_questions(body.domaine)
    rep = _ask(session, body.question, user, body.variantes_retenues, domaine)
    return _payload(rep) if rep.ok else _refus(rep)


@router.post("/expert", response_model=ReponseRequete, responses=REFUS)
def requete_expert(
    body: ExpertIn,
    session: Session = Depends(get_session),
    user: CurrentUser = Depends(lecteur),
) -> ReponseRequete | JSONResponse:
    domaine = domaine_des_questions(body.domaine)
    if refus := _expert_possible(domaine) or _trop_de_filtres(body.filtres):
        return refus
    rep = run_expert(
        session,
        _engine(session),
        body.filtres,
        user.login,
        get_settings(),
        colonnes=body.colonnes,
        tri=body.tri,
        limite=body.limite,
        journaliser=user.authentifie,
    )
    return _payload(rep) if rep.ok else _refus(rep)


@router.post(
    "/export",
    response_model=None,
    responses={
        **REFUS,
        200: {
            "description": "Fichier CSV ou XLSX (avec sa provenance)",
            "content": {CSV_MEDIA_TYPE: {}, XLSX_MEDIA_TYPE: {}},
        },
    },
)
def exporter(
    body: ExportIn,
    format: Literal["csv", "xlsx"] = Query("csv"),
    session: Session = Depends(get_session),
    user: CurrentUser = Depends(lecteur),
) -> Response:
    settings = get_settings()
    domaine = domaine_des_questions(body.domaine)
    if body.requete_id is not None:
        if not user.authentifie:
            raise HTTPException(403, SANS_HISTORIQUE)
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
        rep = _ask(session, body.question, user, body.variantes_retenues, domaine)
    elif body.filtres is not None:
        if refus := _expert_possible(domaine) or _trop_de_filtres(body.filtres):
            return refus
        rep = run_expert(
            session,
            _engine(session),
            body.filtres,
            user.login,
            settings,
            colonnes=body.colonnes,
            tri=body.tri,
            limite=body.limite,
            journaliser=user.authentifie,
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
    domaine: FiltreDomaine,
    limite: int = 50,
    session: Session = Depends(get_session),
    user: CurrentUser = Depends(lecteur),
) -> Historique:
    if not user.authentifie:
        return Historique(requetes=[])
    entrees = historique(session, user.login, user.has(Role.ADMIN), limite, domaine=domaine)
    return Historique.model_validate({"requetes": entrees})


@router.post("/{requete_id}/rejouer", response_model=ReponseRequete, responses=REFUS)
def rejouer_requete(
    requete_id: int,
    session: Session = Depends(get_session),
    user: CurrentUser = Depends(lecteur),
) -> ReponseRequete | JSONResponse:
    if not user.authentifie:
        raise HTTPException(403, SANS_HISTORIQUE)
    try:
        rep = rejouer(
            session, _engine(session), requete_id, user.login, user.has(Role.ADMIN), get_settings()
        )
    except RejeuError as exc:
        raise HTTPException(404, str(exc)) from exc
    return _payload(rep) if rep.ok else _refus(rep)


# Domain the questions are answered on when the screen chose none (« Tous »): real estate,
# as before the choice existed (``nlsql.choix.DOMAINE_PAR_DEFAUT``).
QUESTIONS_DOMAIN = "immobilier"


def domaine_des_questions(domaine: str | None) -> str | None:
    """The checked ``domaine`` the screen sent (``None`` if absent or empty; unknown -> 400)."""
    return domaine_connu(domaine)


@router.get("/schema")
def schema(
    domaine: FiltreDomaine,
    session: Session = Depends(get_session),
    _u: CurrentUser = Depends(lecteur),
) -> SchemaRequetes:
    settings = get_settings()
    dom = get_domain(domaine or QUESTIONS_DOMAIN)
    view = dom.view
    return SchemaRequetes.model_validate(
        {
            "vue": view.name,
            "colonnes": [
                {
                    "nom": nom,
                    "libelle": libelle_colonne(nom, dom.code),
                    "description": desc,
                    "type": column_type(nom),
                }
                for nom, desc in view.columns.items()
            ],
            "operateurs": list(OPERATEURS),
            "max_filtres": MAX_FILTRES,
            "limite_max": settings.sql_max_rows,
            "dictionnaire": build_value_dictionary(
                session, questions=dom.questions, view=view.name, domaine=dom.code
            ),
            "exemples": [e for e in dom.questions.examples if "{" not in e][:NB_EXEMPLES],
        }
    )


# The value dictionary is read from the database; suggestions are asked at every pause in
# typing, so it is kept in memory for a minute, per domain and per database engine (so tests
# stay isolated).
DICTIONNAIRE_TTL_S = 60.0
_cache_dictionnaire: dict[str, dict[str, Any]] = {}


def _dictionnaire(session: Session, code: str) -> dict[str, Any]:
    """The value dictionary of the domain ``code`` (its view, its validated aliases)."""
    engine = _engine(session)
    c = _cache_dictionnaire.get(code)
    if c is None or c["engine"] is not engine or time.monotonic() - c["a"] > DICTIONNAIRE_TTL_S:
        dom = get_domain(code)
        valeur = build_value_dictionary(
            session, questions=dom.questions, view=dom.view.name, domaine=dom.code
        )
        c = {"engine": engine, "a": time.monotonic(), "valeur": valeur}
        _cache_dictionnaire[code] = c
    resultat: dict[str, Any] = c["valeur"]
    return resultat


def vider_cache_dictionnaire() -> None:
    _cache_dictionnaire.clear()


@router.get("/suggestions")
def suggestions(
    domaine: FiltreDomaine,
    q: str = Query("", max_length=2000),
    session: Session = Depends(get_session),
    _u: CurrentUser = Depends(lecteur),
) -> Suggestions:
    """Live suggestions for the text typed so far (nothing under 2 letters)."""
    code = domaine or QUESTIONS_DOMAIN
    trouvees: list[Suggestion] = suggerer(
        None, q, dictionnaire=_dictionnaire(session, code), domaine=code
    )
    return Suggestions.model_validate({"suggestions": trouvees})
