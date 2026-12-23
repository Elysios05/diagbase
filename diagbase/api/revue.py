"""Human review endpoints (Relecteur)."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from diagbase import models as m
from diagbase.api import export_listes
from diagbase.api.documents import FormatDocument, format_document
from diagbase.api.domaines import FiltreDomaine
from diagbase.api.lectures import ChampDeuxLectures, lectures_de
from diagbase.api.pages import ConfianceChamp, Zone, confiances_de, positions_de
from diagbase.api.rapports import RapportResume, pages_du_rapport, rapport_summary
from diagbase.auth import CurrentUser, relecteur
from diagbase.config import get_settings
from diagbase.db import get_session, session_factory
from diagbase.pipeline.workers import effective_settings
from diagbase.quality.aliases import LigneIntrouvable, est_chemin_de_ligne, trouver_ligne
from diagbase.review import priorite
from diagbase.review import service as rv

router = APIRouter(prefix="/api/revue", tags=["revue"])


class DecisionIn(BaseModel):
    champ: str
    choix: rv.Choix
    valeur_ia: str | None = None
    valeur_reference: str | None = None
    valeur_saisie: Any = None
    # Reason confirming an alias between two different cadastral parcels (#82), journaled.
    confirmation_alias: str | None = None


class DecisionsIn(BaseModel):
    decisions: list[DecisionIn] = Field(default_factory=list)


# Reasons are checked in the routes (not with min_length) so the 400 carries a French
# sentence the screens can show as is, instead of a 422 validation list.
class RejetIn(BaseModel):
    motif: str = ""


class LotIn(BaseModel):
    champ: str
    valeur_ia: str | None = None
    valeur_reference: str | None = None
    choix: rv.Choix


class ForceIn(BaseModel):
    motif: str = ""


class EntreeRevue(RapportResume):
    """A report of the review queue, with why it comes at this rank."""

    rang: int  # 1 = to open first
    impact: int  # reports (this one included) one decision on its main cause would repair
    en_revue_depuis: str


class FileRevue(BaseModel):
    """The review queue, most urgent first (rule: ``diagbase.review.priorite``)."""

    regle: str
    rapports: list[EntreeRevue]


class Suivant(BaseModel):
    rapport_id: int | None


class Desaccord(BaseModel):
    champ: str
    valeur_ia: str | None
    valeur_reference: str | None
    critere: str
    message: str
    reference: str | None = None
    extrait: str | None  # exact excerpt of the PDF text around the document's value
    alias_possible: bool  # the "remember the variant" decisions exist for this field


class ChampExtrait(BaseModel):
    champ: str
    valeur: Any
    extrait: str | None
    en_desaccord: bool
    modifiable: bool  # a reviewer may type a new value for it (choice "manuel")


class EcranRevue(BaseModel):
    """Data of the review screen (``review.service.review_screen``)."""

    rapport_id: int
    fichier: str
    format: FormatDocument  # "docx": no preview, the extracted text is shown instead
    statut: m.Statut
    type: str | None  # detected diagnostic type (offered for reclassification, #66)
    raison: str  # "structure" (nothing usable extracted) or "données"
    score: int | None
    retry_structure: int
    retry_donnees: int
    message_erreur: str | None
    erreurs_bloquantes: list[str]
    criteres: list[dict[str, Any]]
    penalites: list[dict[str, Any]]
    desaccords: list[Desaccord]
    champs: list[ChampExtrait]
    extrait_justificatif: str | None
    alertes: list[str]
    verrou_par: str | None
    choix: dict[str, str]
    nb_pages: int | None  # pages of the PDF (None for a Word document), see /pages/{n}
    # Where each value is written, by field path (#105); None = values not located.
    positions: dict[str, list[Zone]] | None
    confiances: dict[str, ConfianceChamp]  # confidence of each non-null field (#104)
    # Fields whose two readings differ (#225); empty without the double reading.
    lectures: list[ChampDeuxLectures]


class Verrou(BaseModel):
    verrou_par: str


class ResultatRevue(BaseModel):
    """Outcome of a decision: stage 1 always done; stage 2 (propagation) may have failed."""

    rapport_id: int
    statut: str
    decisions: int
    alias_crees: list[str]
    autres_corriges: int
    autres_sortis_de_revue: int
    propagation_ok: bool
    message: str
    # Entities added to the learnt reference by this validation (issue #219).
    references_apprises: list[str]


class GroupeCause(BaseModel):
    """One cause of the queue: same field, same document value, same reference value."""

    champ: str
    valeur_ia: str | None
    valeur_reference: str | None
    alias_possible: bool
    rapports: list[int]
    nb: int
    verrouilles: int  # reports of the cause a reviewer has open (skipped by a batch decision)


class GroupeIllisible(BaseModel):
    """Reports held by a verdict left unreadable on a scan, grouped by field.

    No batch decision: each verdict has to be read on its own document."""

    champ: str
    motif: str
    rapports: list[int]
    nb: int


class Triage(BaseModel):
    """The review queue grouped by cause (``review.service.triage``), largest first."""

    groupes: list[GroupeCause]
    verdicts_illisibles: list[GroupeIllisible]
    structure_inexploitable: list[int]
    autres_causes: list[int]


class ResultatLot(BaseModel):
    """Outcome of a decision applied to every report of a cause."""

    traites: int
    verrouilles_ignores: int
    corriges_par_propagation: int
    message: str


# Measures are {valeur, unite} objects (and the type drives the whole extraction): a
# reviewer cannot retype them in one text box; "relancer" or "rejeter" are the way out.
MESURES = {"resultat.consommation_energie", "resultat.emissions_ges", "resultat.concentration_max"}


def champ_modifiable(champ: str, valeur: Any) -> bool:
    """Same rule as the HTMX screen: plain values only, plus the surface (number in m²)."""
    if champ == "type_diagnostic" or champ in MESURES:
        return False
    return champ == "bien.surface" or valeur is None or isinstance(valeur, str | int | float)


def _ecran(session: Session, r: m.Rapport) -> EcranRevue:
    data = rv.review_screen(session, r)
    data["type"] = r.type_detecte
    data["format"] = format_document(r)
    data["nb_pages"] = pages_du_rapport(r)
    data["positions"] = positions_de(r)
    data["confiances"] = confiances_de(session, r)
    for c in data["champs"]:
        c["modifiable"] = data["raison"] != "structure" and champ_modifiable(
            c["champ"], c["valeur"]
        )
    data["lectures"] = lectures_de(r, {c["champ"] for c in data["champs"] if c["modifiable"]})
    return EcranRevue.model_validate(data)


REGLE_PRIORITE = (
    "Les rapports dont la cause touche le plus de rapports d'abord (une décision les corrige "
    "tous), puis ceux qui attendent depuis le plus longtemps."
)


def _settings() -> Any:
    with session_factory()() as session:
        return effective_settings(session, get_settings())


def _http(exc: rv.RevueError) -> HTTPException:
    return HTTPException(409 if isinstance(exc, rv.RevueVerrouillee) else 400, str(exc))


class RefusAlias(BaseModel):
    """409 of a decision: an alias needs a confirmation with a reason (#82)."""

    detail: str
    code: str  # "alias_cadastre_a_confirmer": the screen offers « Confirmer quand même »


def _ids_du_domaine(session: Session, domaine: str) -> set[int]:
    """Reports under review that belong to ``domaine``."""
    return set(
        session.scalars(
            select(m.Rapport.id).where(
                m.Rapport.statut == m.Statut.REVIEW_REQUIRED.value, m.Rapport.domaine == domaine
            )
        )
    )


def _file(session: Session, domaine: str | None) -> FileRevue:
    entrees = priorite.file_de_revue(session)
    if domaine:  # same order, restricted to the domain; ranks count what is shown
        ids = _ids_du_domaine(session, domaine)
        entrees = [e for e in entrees if e.rapport_id in ids]
    rapports = {
        r.id: r
        for r in session.scalars(
            select(m.Rapport).where(m.Rapport.id.in_([e.rapport_id for e in entrees]))
        )
    }
    return FileRevue(
        regle=REGLE_PRIORITE,
        rapports=[
            EntreeRevue(
                **rapport_summary(rapports[e.rapport_id]),
                rang=rang,
                impact=e.impact,
                en_revue_depuis=e.en_revue_depuis.isoformat(timespec="seconds"),
            )
            for rang, e in enumerate(entrees, start=1)
        ],
    )


@router.get("")
def file_de_revue(
    domaine: FiltreDomaine,
    session: Session = Depends(get_session),
    _u: CurrentUser = Depends(relecteur),
) -> FileRevue:
    return _file(session, domaine)


COLONNES_FILE = [
    "Rang",
    "N°",
    "Fichier",
    "Domaine",
    "Type",
    "Score",
    "Désaccords",
    "Rapports réparés par une décision",
    "En revue depuis",
    "Ouvert par",
    "Erreurs bloquantes",
]


@router.get("/export", response_model=None, responses=export_listes.REPONSE_FICHIER)
def exporter_file(
    domaine: FiltreDomaine,
    format: export_listes.FormatExport = Query("csv"),
    session: Session = Depends(get_session),
    user: CurrentUser = Depends(relecteur),
) -> Response:
    """The review queue as a CSV or Excel file, in its order (same domain filter)."""
    file = _file(session, domaine)
    entrees = file.rapports[: export_listes.MAX_LIGNES_EXPORT]
    lignes = [
        [
            e.rang,
            e.id,
            e.fichier,
            export_listes.libelle_domaine(e.domaine),
            export_listes.libelle_type(e.type),
            e.score,
            e.nb_desaccords,
            e.impact,
            export_listes.date_fr(e.en_revue_depuis),
            e.verrou_par or "",
            " ; ".join(e.erreurs_bloquantes),
        ]
        for e in entrees
    ]
    provenance = {
        "liste": "File de revue",
        "domaine": export_listes.libelle_domaine(domaine) or "Tous",
        "ordre": file.regle,
        "par": user.login,
    }
    tronque = len(file.rapports) > len(entrees)
    return export_listes.fichier(COLONNES_FILE, lignes, format, "revue", provenance, tronque)


@router.get("/triage")
def triage(
    domaine: FiltreDomaine,
    session: Session = Depends(get_session),
    _u: CurrentUser = Depends(relecteur),
) -> Triage:
    data = rv.triage(session)
    if domaine:
        data = _triage_du_domaine(session, data, domaine)
    return Triage.model_validate(data)


def _triage_du_domaine(session: Session, data: dict[str, Any], domaine: str) -> dict[str, Any]:
    """The causes of ``rv.triage`` kept to the reports of ``domaine``, same sort order.

    Field paths belong to one domain (tested by the registry), so a cause practically never
    spans two domains; when it does, the batch decision still applies to the whole cause."""
    ids = _ids_du_domaine(session, domaine)
    now = m.utcnow()
    verrouilles = {
        r.id
        for r in session.scalars(select(m.Rapport).where(m.Rapport.id.in_(ids)))
        if r.verrou_par and r.verrou_jusqua and r.verrou_jusqua > now
    }

    def garder(groupes: list[dict[str, Any]], avec_verrous: bool) -> list[dict[str, Any]]:
        out = []
        for g in groupes:
            rapports = [rid for rid in g["rapports"] if rid in ids]
            if rapports:
                g = {**g, "rapports": rapports, "nb": len(rapports)}
                if avec_verrous:
                    g["verrouilles"] = sum(1 for rid in rapports if rid in verrouilles)
                out.append(g)
        return sorted(out, key=lambda g: (-g["nb"], g["champ"]))

    return {
        "groupes": garder(data["groupes"], True),
        "verdicts_illisibles": garder(data["verdicts_illisibles"], False),
        "structure_inexploitable": [r for r in data["structure_inexploitable"] if r in ids],
        "autres_causes": [r for r in data["autres_causes"] if r in ids],
    }


@router.post("/lot")
def decision_par_lot(body: LotIn, user: CurrentUser = Depends(relecteur)) -> ResultatLot:
    if body.choix is rv.Choix.MANUEL:
        # A typed value belongs to one report: it cannot be applied to a whole cause.
        raise HTTPException(400, "Une saisie manuelle se fait rapport par rapport.")
    try:
        res = rv.decide_group(
            session_factory(),
            body.champ,
            body.valeur_ia,
            body.valeur_reference,
            body.choix,
            user.login,
            _settings(),
        )
    except rv.RevueError as exc:
        raise _http(exc) from exc
    return ResultatLot.model_validate(res)


@router.get("/suivant")
def suivant(
    domaine: FiltreDomaine,
    apres: int | None = None,
    session: Session = Depends(get_session),
    user: CurrentUser = Depends(relecteur),
) -> Suivant:
    if not domaine:
        return Suivant(rapport_id=rv.next_report(session, user.login, apres))
    return Suivant(rapport_id=_suivant_du_domaine(session, user.login, apres, domaine))


def _suivant_du_domaine(session: Session, user: str, apres: int | None, domaine: str) -> int | None:
    """``rv.next_report`` restricted to ``domaine``: same queue order, same lock rule (skip a
    colleague's active lock), same wrap-around after ``apres``; never ``apres`` itself."""
    ids_domaine = _ids_du_domaine(session, domaine)
    ids = [
        e.rapport_id
        for e in priorite.file_de_revue(session)
        if e.verrou_par in (None, user) and e.rapport_id in ids_domaine
    ]
    if apres is None or apres not in ids:
        return ids[0] if ids else None
    i = ids.index(apres)
    suivants = ids[i + 1 :] + ids[:i]
    return suivants[0] if suivants else None


@router.get("/{rapport_id}")
def ecran(
    rapport_id: int, session: Session = Depends(get_session), _u: CurrentUser = Depends(relecteur)
) -> EcranRevue:
    r = session.get(m.Rapport, rapport_id)
    if r is None:
        raise HTTPException(404, f"Rapport n° {rapport_id} introuvable.")
    return _ecran(session, r)


@router.post("/{rapport_id}/verrou")
def verrouiller(
    rapport_id: int,
    reprendre: bool = False,
    session: Session = Depends(get_session),
    user: CurrentUser = Depends(relecteur),
) -> Verrou:
    try:
        rv.acquire_lock(session, rapport_id, user.login, get_settings(), reprendre=reprendre)
    except rv.RevueError as exc:
        raise _http(exc) from exc
    return Verrou(verrou_par=user.login)


@router.delete("/{rapport_id}/verrou")
def deverrouiller(
    rapport_id: int, session: Session = Depends(get_session), user: CurrentUser = Depends(relecteur)
) -> dict[str, str]:
    rv.release_lock(session, rapport_id, user.login)
    return {"statut": "libéré"}


def _check_manuel(session: Session, rapport_id: int, decisions: list[DecisionIn]) -> None:
    """A typed value: non-empty, and only for a field the screen offers to correct."""
    manuelles = [d for d in decisions if d.choix is rv.Choix.MANUEL]
    if not manuelles:
        return
    r = session.get(m.Rapport, rapport_id)
    if r is None:
        raise HTTPException(404, f"Rapport n° {rapport_id} introuvable.")
    modifiables = {c.champ for c in _ecran(session, r).champs if c.modifiable}
    for d in manuelles:
        if d.champ not in modifiables:
            if est_chemin_de_ligne(d.champ):  # say why this row cannot be corrected (#237)
                try:
                    trouver_ligne(r.json_extrait or {}, d.champ)
                except LigneIntrouvable as exc:
                    raise HTTPException(400, str(exc)) from exc
            raise HTTPException(400, f"Le champ {d.champ} ne se corrige pas à la main.")
        if d.valeur_saisie is None or not str(d.valeur_saisie).strip():
            raise HTTPException(400, f"Saisissez une valeur pour le champ {d.champ}.")


@router.post(
    "/{rapport_id}/decisions",
    response_model=ResultatRevue,
    responses={409: {"model": RefusAlias, "description": "Alias à confirmer, ou verrou"}},
)
def decider(
    rapport_id: int,
    body: DecisionsIn,
    session: Session = Depends(get_session),
    user: CurrentUser = Depends(relecteur),
) -> ResultatRevue | JSONResponse:
    """The four decisions of SPEC §6 on disagreements, plus fields corrected by hand."""
    _check_manuel(session, rapport_id, body.decisions)
    decisions = [rv.Decision(**d.model_dump()) for d in body.decisions]
    try:
        res = rv.apply_decisions(session_factory(), rapport_id, user.login, decisions, _settings())
    except rv.AliasARevoir as exc:
        # Same shape as an HTTPException body, plus a stable code the screen can test.
        refus = RefusAlias(detail=str(exc), code=exc.code)
        return JSONResponse(status_code=409, content=refus.model_dump())
    except rv.RevueError as exc:
        raise _http(exc) from exc
    return ResultatRevue.model_validate(res.__dict__)


@router.post("/{rapport_id}/forcer")
def forcer(rapport_id: int, body: ForceIn, user: CurrentUser = Depends(relecteur)) -> ResultatRevue:
    try:
        res = rv.force_validate(session_factory(), rapport_id, user.login, body.motif, _settings())
    except rv.RevueError as exc:
        raise _http(exc) from exc
    return ResultatRevue.model_validate(res.__dict__)


@router.post("/{rapport_id}/relancer")
def relancer(
    rapport_id: int, session: Session = Depends(get_session), user: CurrentUser = Depends(relecteur)
) -> RapportResume:
    try:
        r = rv.relancer(session, rapport_id, user.login)
    except rv.RevueError as exc:
        raise _http(exc) from exc
    return RapportResume.model_validate(rapport_summary(r))


@router.post("/{rapport_id}/rejeter")
def rejeter(
    rapport_id: int,
    body: RejetIn,
    session: Session = Depends(get_session),
    user: CurrentUser = Depends(relecteur),
) -> RapportResume:
    if len(body.motif.strip()) < 3:
        raise HTTPException(400, "Indiquez le motif du rejet (au moins 3 caractères).")
    try:
        r = rv.rejeter(session, rapport_id, user.login, body.motif.strip())
    except rv.RevueError as exc:
        raise _http(exc) from exc
    return RapportResume.model_validate(rapport_summary(r))
