"""Reports: deposit, queue, details, source PDF."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Literal

from fastapi import (
    APIRouter,
    Depends,
    File,
    Form,
    Header,
    HTTPException,
    Query,
    Response,
    UploadFile,
)
from fastapi.responses import FileResponse
from pydantic import BaseModel
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from diagbase import models as m
from diagbase.api import depot_lot, export_listes
from diagbase.api.detail_generique import ChampDocument, ListeDocument, detail_generique
from diagbase.api.documents import (
    ACCEPT,
    MEDIA_TYPES,
    FormatDocument,
    format_document,
    nom_telechargement,
)
from diagbase.api.domaines import FiltreDomaine
from diagbase.api.indicateurs import apercu_du_rapport
from diagbase.api.lectures import ChampDeuxLectures, lectures_de
from diagbase.api.pages import (
    LARGEUR_DEFAUT,
    LARGEUR_MAX,
    LARGEUR_MIN,
    ConfianceChamp,
    Zone,
    confiances_de,
    nb_pages,
    positions_de,
    rendre_page,
)
from diagbase.auth import CurrentUser, admin, lecteur, relecteur
from diagbase.config import Settings, get_settings
from diagbase.db import get_session
from diagbase.domaines import all_types
from diagbase.historique import lister_historique
from diagbase.pipeline.depot import ACCEPTED_FORMATS, MAX_SIZE, DepotRefuse, check_domain, deposit
from diagbase.pipeline.reclassement import ReclassementRefuse, reclassify
from diagbase.pipeline.relance import RelanceRefusee, restart_from_error
from diagbase.quality import explication as ex
from diagbase.quality.libelles import libelle_champ

router = APIRouter(prefix="/api/rapports", tags=["rapports"])


def rapport_summary(r: m.Rapport) -> dict[str, Any]:
    ev = r.evaluation or {}
    apercu = apercu_du_rapport(r)
    return {
        "id": r.id,
        "fichier": r.fichier_source,
        "format": format_document(r),
        "statut": r.statut,
        "type": r.type_detecte,
        "domaine": r.domaine,
        "score": r.score_qualite,
        "retry_structure": r.retry_structure,
        "retry_donnees": r.retry_donnees,
        "depose_le": r.depose_le.isoformat(timespec="seconds"),
        "depose_par": r.depose_par,
        "maj_le": r.maj_le.isoformat(timespec="seconds") if r.maj_le else None,
        "nb_desaccords": len(ev.get("desaccords", [])),
        "erreurs_bloquantes": ev.get("erreurs_bloquantes", []),
        "verrou_par": r.verrou_par,
        "ocr": r.ocr_utilise,
        "cout_ia": round(r.cout_ia_estime, 5),
        "message": r.message_erreur,
        "tiers": apercu.tiers,
        "montant": apercu.montant,
    }


class RapportResume(BaseModel):
    """One line of the follow-up list (same keys as :func:`rapport_summary`)."""

    id: int
    fichier: str
    format: FormatDocument  # "pdf" or "docx" (Word): a .docx has no preview, its text is shown
    statut: m.Statut
    type: str | None
    domaine: str | None  # code of the report's domain; None until it is known (P3-1a)
    score: int | None
    retry_structure: int
    retry_donnees: int
    depose_le: str
    depose_par: str | None
    maj_le: str | None
    nb_desaccords: int
    erreurs_bloquantes: list[str]
    verrou_par: str | None
    ocr: bool
    cout_ia: float
    message: str | None
    # Read in the document (invoices: supplier and total TTC in euros), so not verified as
    # long as the report is in review; None = not read, or no such value in this domain.
    tiers: str | None
    montant: float | None


class ListeRapports(BaseModel):
    """Counters for every status (zeros included) and the most recently updated reports."""

    compteurs: dict[m.Statut, int]
    rapports: list[RapportResume]


class RapportDepose(BaseModel):
    """One report made from a deposited file, with where it comes from in a bundle."""

    id: int
    type: str | None  # diagnostic type, when already known (None right after a new deposit)
    page_debut: int | None  # pages of the bundle (None for a single file)
    page_fin: int | None


class ResultatDepot(BaseModel):
    """Outcome of one deposited file.

    ``action``: ``cree`` (new report), ``remplace`` (a report under review, rejected or in
    error was reset with this file), ``doublon`` (same content already processed: ignored),
    ``refuse`` (not a PDF, too large, or still being processed; ``message`` says why).

    A bundle (« liasse ») holding several diagnostics is split into one report per diagnostic:
    ``liasse_id`` is set, ``rapport_ids`` / ``rapports`` list them in page order and
    ``rapport_id`` is the first one. A single file gives one report and ``liasse_id`` null;
    a refused file gives none.
    """

    fichier: str
    action: Literal["cree", "remplace", "doublon", "refuse"]
    rapport_id: int | None
    message: str
    nb_rapports: int
    rapport_ids: list[int]
    rapports: list[RapportDepose]
    liasse_id: int | None


class ReponseDepot(BaseModel):
    """One result per file, in the order they were sent."""

    resultats: list[ResultatDepot]


class LimitesDepot(BaseModel):
    """What the server accepts, so the deposit screen can say it before sending."""

    formats: list[str]
    accept: str
    taille_max_mo: int
    dossier_surveille: str
    # Batch deposit (issue #215): .zip archives, cap per sending.
    taille_max_archive_mo: int
    max_documents: int


def _refus(name: str, message: str) -> ResultatDepot:
    return ResultatDepot(
        fichier=name,
        action="refuse",
        rapport_id=None,
        message=message,
        nb_rapports=0,
        rapport_ids=[],
        rapports=[],
        liasse_id=None,
    )


def _too_large(name: str) -> str:
    return f"« {name} » dépasse {MAX_SIZE // (1024 * 1024)} Mo"


@router.post("")
async def deposer(
    fichiers: list[UploadFile] = File(
        ..., description="Documents (PDF, .docx) ou archives .zip qui en contiennent."
    ),
    # Optional (P2-0b, docs/domaines.md §5): fixes the domain of every file sent and limits the
    # type detection to it; without it the domain is detected.
    domaine: str | None = Form(
        None, description="Code du domaine des documents (facultatif ; sinon détecté)."
    ),
    session: Session = Depends(get_session),
    user: CurrentUser = Depends(relecteur),
) -> ReponseDepot:
    """Deposit files: one result per document, in order. A .zip archive is opened and each
    document in it gets its own result (``fichier`` = « archive.zip › chemin »), issue #215."""
    try:
        check_domain(domaine)
    except DepotRefuse as exc:
        raise HTTPException(400, str(exc)) from exc
    settings = get_settings()
    resultats: list[ResultatDepot] = []
    nb_documents = 0

    def deposer_un(el: depot_lot.Element) -> None:
        nonlocal nb_documents
        if el.refus is not None or el.contenu is None:
            resultats.append(_refus(el.affiche, el.refus or _too_large(el.affiche)))
            return
        if nb_documents >= depot_lot.MAX_DOCUMENTS:
            resultats.append(_refus(el.affiche, depot_lot.refus_limite(el.affiche)))
            return
        nb_documents += 1
        resultats.append(_deposer_contenu(session, el, user.login, settings, domaine))

    for f in fichiers:
        name = f.filename or "rapport.pdf"
        if depot_lot.est_archive(f.file):
            if f.size is not None and f.size > depot_lot.MAX_ARCHIVE:
                resultats.append(_refus(name, _archive_too_large(name)))
                continue
            for el in depot_lot.deplier(name, f.file):
                deposer_un(el)
            continue
        # Refuse an oversized file before reading it into memory (deposit() checks again).
        if f.size is not None and f.size > MAX_SIZE:
            resultats.append(_refus(name, _too_large(name)))
            continue
        deposer_un(depot_lot.Element(name, name, contenu=await f.read()))
    return ReponseDepot(resultats=resultats)


def _archive_too_large(name: str) -> str:
    return f"« {name} » dépasse {depot_lot.MAX_ARCHIVE // depot_lot.MO} Mo"


def _deposer_contenu(
    session: Session,
    el: depot_lot.Element,
    login: str,
    settings: Settings,
    domaine: str | None,
) -> ResultatDepot:
    assert el.contenu is not None
    try:
        res = deposit(session, el.nom, el.contenu, login, settings, domaine)
        session.commit()
    except DepotRefuse as exc:
        session.rollback()
        return _refus(el.affiche, str(exc))
    # model_validate checks that the pipeline's action is one of the documented values.
    return ResultatDepot.model_validate(
        {
            "fichier": el.affiche,
            "action": res.action,
            "rapport_id": res.rapport.id,
            "message": res.message,
            "nb_rapports": res.nb_rapports,
            "rapport_ids": [r.id for r in res.rapports],
            "rapports": [
                RapportDepose(
                    id=r.id,
                    type=r.type_detecte,
                    page_debut=r.pages_liasse_debut,
                    page_fin=r.pages_liasse_fin,
                )
                for r in res.rapports
            ],
            "liasse_id": res.liasse.id if res.liasse is not None else None,
        }
    )


@router.get("/limites-depot")
def limites_depot(_u: CurrentUser = Depends(relecteur)) -> LimitesDepot:
    return LimitesDepot(
        formats=list(ACCEPTED_FORMATS.values()),
        accept=ACCEPT + ",application/zip,.zip",
        taille_max_mo=MAX_SIZE // (1024 * 1024),
        dossier_surveille=str(get_settings().inbox_dir),
        taille_max_archive_mo=depot_lot.MAX_ARCHIVE // depot_lot.MO,
        max_documents=depot_lot.MAX_DOCUMENTS,
    )


class TypeDiagnosticOption(BaseModel):
    """A diagnostic type of the referential, offered when reclassifying a report."""

    code: str
    libelle: str


@router.get("/types-diagnostic")
def types_diagnostic(_u: CurrentUser = Depends(lecteur)) -> list[TypeDiagnosticOption]:
    """The diagnostic types of the referential, in its order (the reclassify list)."""
    # Read from the registry: the document types of every domain, in their order (P1-8).
    return [TypeDiagnosticOption(code=t.code, libelle=t.libelle) for t in all_types().values()]


@router.get("")
def lister(
    domaine: FiltreDomaine,
    statut: str | None = None,
    limite: int = 100,
    session: Session = Depends(get_session),
    _u: CurrentUser = Depends(lecteur),
) -> ListeRapports:
    q = select(m.Rapport).order_by(m.Rapport.maj_le.desc()).limit(min(limite, 1000))
    compter = select(m.Rapport.statut, func.count()).group_by(m.Rapport.statut)
    if statut:
        q = q.where(m.Rapport.statut == statut)
    if domaine:  # counters and list of this domain only (P3-1a)
        q = q.where(m.Rapport.domaine == domaine)
        compter = compter.where(m.Rapport.domaine == domaine)
    counts = dict(session.execute(compter).all())
    return ListeRapports(
        compteurs={s: counts.get(s.value, 0) for s in m.Statut},
        rapports=[RapportResume(**rapport_summary(r)) for r in session.scalars(q).all()],
    )


COLONNES_SUIVI = [
    "N°",
    "Fichier",
    "Domaine",
    "Type",
    "État",
    "Score",
    "Désaccords",
    "Déposé le",
    "Déposé par",
    "Mis à jour le",
    "Message",
]


@router.get("/export", response_model=None, responses=export_listes.REPONSE_FICHIER)
def exporter_suivi(
    domaine: FiltreDomaine,
    statut: str | None = None,
    format: export_listes.FormatExport = Query("csv"),
    session: Session = Depends(get_session),
    user: CurrentUser = Depends(lecteur),
) -> Response:
    """The follow-up list as a CSV or Excel file, with the same filters (state, domain)."""
    if statut and _statut(statut) is None:
        raise HTTPException(400, f"État inconnu : « {statut} ».")
    q = select(m.Rapport).order_by(m.Rapport.maj_le.desc(), m.Rapport.id.desc())
    if statut:
        q = q.where(m.Rapport.statut == statut)
    if domaine:
        q = q.where(m.Rapport.domaine == domaine)
    rapports = list(session.scalars(q.limit(export_listes.MAX_LIGNES_EXPORT + 1)))
    tronque = len(rapports) > export_listes.MAX_LIGNES_EXPORT
    lignes = []
    for r in rapports[: export_listes.MAX_LIGNES_EXPORT]:
        s = rapport_summary(r)
        lignes.append(
            [
                s["id"],
                s["fichier"],
                export_listes.libelle_domaine(s["domaine"]),
                export_listes.libelle_type(s["type"]),
                export_listes.libelle_statut(s["statut"]),
                s["score"],
                s["nb_desaccords"],
                export_listes.date_fr(s["depose_le"]),
                s["depose_par"] or "",
                export_listes.date_fr(s["maj_le"]),
                s["message"] or "",
            ]
        )
    provenance = {
        "liste": "Suivi des rapports",
        "domaine": export_listes.libelle_domaine(domaine) or "Tous",
        "état": export_listes.libelle_statut(statut) if statut else "Tous",
        "par": user.login,
    }
    return export_listes.fichier(COLONNES_SUIVI, lignes, format, "suivi", provenance, tronque)


def _get(session: Session, rapport_id: int) -> m.Rapport:
    r = session.get(m.Rapport, rapport_id)
    if r is None:
        raise HTTPException(404, f"Rapport n° {rapport_id} introuvable.")
    return r


class EvenementJournal(BaseModel):
    """One line of a report's journal (a status change or another event)."""

    horodatage: str
    evenement: str
    transition: str
    etat_avant: m.Statut | None
    etat_apres: m.Statut | None
    acteur: str
    detail: str | None


class BienIdentite(BaseModel):
    """Identity of a property, as written in the document or as stored in the base."""

    adresse: str | None = None
    code_postal: str | None = None
    ville: str | None = None
    lot: str | None = None
    type_bien: str | None = None
    annee_construction: int | None = None
    surface: float | None = None  # m²
    reference_cadastrale: str | None = None


class DiagnosticVerse(BaseModel):
    """A diagnostic committed to the base from this report."""

    id: int
    type_diagnostic: str
    statut: str
    date_visite: str
    date_validite: str | None
    validite_illimitee: bool
    classe: str | None
    valeur: float | None
    unite: str | None
    resultat_binaire: bool | None
    nb_points_controle: int
    nb_anomalies: int
    synthese: str | None
    extrait_justificatif: str | None
    bien: BienIdentite


class LiasseOrigine(BaseModel):
    """The bundle a report was split from; the whole file is at ``/{id}/liasse``."""

    id: int
    fichier: str
    nb_pages: int
    page_debut: int | None
    page_fin: int | None


class RapportDetail(RapportResume):
    """Everything the detail screen shows about one report."""

    liasse: LiasseOrigine | None  # None for a report deposited as a single file

    bien: BienIdentite | None  # as extracted from the document (None before extraction)
    extrait_justificatif: str | None
    alertes: list[str]
    json_extrait: dict[str, Any] | None
    evaluation: dict[str, Any] | None
    neutralisations: list[str]
    diagnostics: list[DiagnosticVerse]
    journal: list[EvenementJournal]
    nb_pages: int | None  # pages of the PDF (None for a Word document), see /pages/{n}
    # Where each value is written, by field path (#105); None = values not located.
    positions: dict[str, list[Zone]] | None
    confiances: dict[str, ConfianceChamp]  # confidence of each non-null field (#104)
    # Fields whose two readings differ (#225), settled ones included; read-only here.
    lectures: list[ChampDeuxLectures]
    # Every domain (P3-1a): extracted values read from the type's schema and labels.
    champs: list[ChampDocument]
    listes: list[ListeDocument]


def _statut(value: str | None) -> m.Statut | None:
    try:
        return m.Statut(value) if value else None
    except ValueError:  # an older status name: show the raw transition text only
        return None


def _bien_extrait(payload: dict[str, Any] | None) -> BienIdentite | None:
    bien = (payload or {}).get("bien")
    if not isinstance(bien, dict):
        return None
    surface = bien.get("surface")
    if isinstance(surface, dict):  # {"valeur": 64.0, "unite": "m²"}
        surface = surface.get("valeur")
    annee = bien.get("annee_construction")
    return BienIdentite(
        adresse=bien.get("adresse"),
        code_postal=bien.get("code_postal"),
        ville=bien.get("ville"),
        lot=None if bien.get("lot") is None else str(bien.get("lot")),
        type_bien=bien.get("type_bien"),
        annee_construction=annee if isinstance(annee, int) else None,
        surface=surface if isinstance(surface, int | float) else None,
        reference_cadastrale=bien.get("reference_cadastrale"),
    )


def _diagnostic(d: m.Diagnostic) -> DiagnosticVerse:
    b = d.bien
    return DiagnosticVerse(
        id=d.id,
        type_diagnostic=d.type_diagnostic,
        statut=d.statut,
        date_visite=d.date_visite.isoformat(),
        date_validite=d.date_validite.isoformat() if d.date_validite else None,
        validite_illimitee=d.validite_illimitee,
        classe=d.classe,
        valeur=d.valeur,
        unite=d.unite,
        resultat_binaire=d.resultat_binaire,
        nb_points_controle=len(d.points_controle),
        nb_anomalies=sum(1 for p in d.points_controle if p.resultat == "ANOMALIE"),
        synthese=d.synthese,
        extrait_justificatif=d.extrait_justificatif,
        bien=BienIdentite(
            adresse=b.adresse,
            code_postal=b.code_postal,
            ville=b.ville,
            lot=b.lot,
            type_bien=b.type_bien,
            annee_construction=b.annee_construction,
            surface=b.surface,
            reference_cadastrale=b.reference_cadastrale,
        ),
    )


@router.get("/{rapport_id}")
def detail(
    rapport_id: int, session: Session = Depends(get_session), _u: CurrentUser = Depends(lecteur)
) -> RapportDetail:
    r = _get(session, rapport_id)
    journal = session.scalars(
        select(m.Journal).where(m.Journal.rapport_id == r.id).order_by(m.Journal.id)
    ).all()
    diagnostics = session.scalars(
        select(m.Diagnostic).where(m.Diagnostic.rapport_id == r.id).order_by(m.Diagnostic.id)
    ).all()
    payload = r.json_extrait
    liasse = r.liasse
    champs, listes = detail_generique(payload)
    return RapportDetail(
        **rapport_summary(r),
        liasse=None
        if liasse is None
        else LiasseOrigine(
            id=liasse.id,
            fichier=liasse.fichier_source,
            nb_pages=liasse.nb_pages,
            page_debut=r.pages_liasse_debut,
            page_fin=r.pages_liasse_fin,
        ),
        bien=_bien_extrait(payload),
        extrait_justificatif=(payload or {}).get("extrait_justificatif"),
        alertes=[str(a) for a in (payload or {}).get("alertes") or []],
        json_extrait=payload,
        evaluation=r.evaluation,
        neutralisations=list(r.neutralisations or []),
        diagnostics=[_diagnostic(d) for d in diagnostics],
        journal=[
            EvenementJournal(
                horodatage=j.horodatage.isoformat(timespec="seconds"),
                evenement=j.evenement,
                transition=j.transition,
                etat_avant=_statut(j.etat_avant),
                etat_apres=_statut(j.etat_apres),
                acteur=j.acteur,
                detail=j.detail,
            )
            for j in journal
        ],
        nb_pages=pages_du_rapport(r),
        positions=positions_de(r),
        confiances=confiances_de(session, r),
        lectures=lectures_de(r),
        champs=champs,
        listes=listes,
    )


# --- Actions on one report: restart from ERROR (#87), reclassify (#66) ------------------


class RelanceIn(BaseModel):
    # Checked by the pipeline function (not min_length): its refusal is a French sentence.
    motif: str = ""


class ReclassementIn(BaseModel):
    type_diagnostic: str
    motif: str | None = None


@router.post("/{rapport_id}/relance-erreur")
def relancer_erreur(
    rapport_id: int,
    body: RelanceIn,
    session: Session = Depends(get_session),
    user: CurrentUser = Depends(admin),
) -> RapportResume:
    """ERROR -> DISCOVERED, administrators only, mandatory reason (journal: relance_manuelle)."""
    r = _get(session, rapport_id)
    try:
        restart_from_error(session, r, user.login, user.role.value, body.motif)
    except RelanceRefusee as exc:
        session.rollback()
        raise HTTPException(400, str(exc)) from exc
    session.commit()
    return RapportResume(**rapport_summary(r))


@router.post("/{rapport_id}/reclasser")
def reclasser(
    rapport_id: int,
    body: ReclassementIn,
    session: Session = Depends(get_session),
    user: CurrentUser = Depends(relecteur),
) -> RapportResume:
    """Back to extraction with a forced type (journal: reclassement). Review or error only."""
    r = _get(session, rapport_id)
    # A colleague holding the review lock is deciding on this report: do not pull it away.
    if (
        r.statut == m.Statut.REVIEW_REQUIRED
        and r.verrou_par not in (None, user.login)
        and r.verrou_jusqua is not None
        and r.verrou_jusqua > m.utcnow()
    ):
        raise HTTPException(409, f"Rapport en cours de revue par {r.verrou_par}.")
    etait_en_revue = r.statut == m.Statut.REVIEW_REQUIRED
    motif = (body.motif or "").strip() or None
    try:
        reclassify(session, r, body.type_diagnostic, user.login, motif)
    except ReclassementRefuse as exc:
        session.rollback()
        raise HTTPException(400, str(exc)) from exc
    if etait_en_revue:
        # The report leaves review: every reviewer's draft is obsolete.
        session.execute(delete(m.BrouillonRevue).where(m.BrouillonRevue.rapport_id == r.id))
    session.commit()
    return RapportResume(**rapport_summary(r))


# --- Explained quality score (issue #5) -------------------------------------------------


class ControleExplique(BaseModel):
    libelle: str
    reussi: bool
    neutralise: bool  # neutralised by a reviewer: counted as passed
    points_perdus: float
    detail: str
    champs: list[str]
    champs_libelles: list[str]  # same fields, in plain French (diagbase.quality.libelles)


class CritereExplique(BaseModel):
    code: str
    libelle: str
    poids: int
    applicable: bool
    poids_effectif: float  # share of the 100 points once non-applicable criteria are removed
    points: float
    points_perdus: float
    nb_controles: int
    nb_reussis: int
    raison: str
    champs_en_cause: list[str]
    champs_en_cause_libelles: list[str]  # same fields, in plain French
    controles: list[ControleExplique]


class PenaliteExpliquee(BaseModel):
    motif: str
    points: int


class ScoreExplique(BaseModel):
    """Readable explanation of the stored score (``diagbase.quality.explication``).

    ``total_criteres - total_penalites + ajustement == somme == score``.
    """

    rapport_id: int | None
    score: int
    seuil: int
    valide: bool
    synthese: str
    criteres: list[CritereExplique]
    penalites: list[PenaliteExpliquee]
    ajustement: float
    ajustement_motif: str
    erreurs_bloquantes: list[str]
    champs_en_cause: list[str]
    champs_en_cause_libelles: list[str]  # same fields, in plain French
    version_moteur: str | None
    total_criteres: float
    total_penalites: int
    somme: float
    # Entities not checked against a registry (empty, or absent from a learnt one): the
    # screen shows « non vérifié contre un registre » (issue #219).
    non_verifie_registre: list[str]


@router.get(
    "/{rapport_id}/score",
    responses={404: {"description": "Rapport introuvable"}, 409: {"description": "Pas de score"}},
)
def score(
    rapport_id: int, session: Session = Depends(get_session), _u: CurrentUser = Depends(lecteur)
) -> ScoreExplique:
    """Explained quality score: criteria, points, reasons, fields at fault, penalties."""
    r = _get(session, rapport_id)
    try:
        explication = ex.expliquer_score(r)
    except ex.ScoreIndisponible:
        raise HTTPException(
            409, f"Le rapport n° {rapport_id} n'a pas encore de score qualité."
        ) from None
    except ex.EvaluationIncoherente as exc:
        raise HTTPException(
            409,
            f"Le score du rapport n° {rapport_id} ne peut pas être expliqué : l'évaluation "
            f"enregistrée ne correspond plus au score ({exc}). Relancez l'extraction.",
        ) from exc
    return ScoreExplique.model_validate(explication.to_dict())


class ChangementValeur(BaseModel):
    """One change of one extracted value of a report (issue #131), oldest first."""

    id: int
    cree_le: str
    champ: str  # path, the same as the keys of the positions (e.g. "bien.adresse")
    champ_libelle: str  # same field, in plain French
    ancienne_valeur: Any
    nouvelle_valeur: Any
    source: m.SourceChangement
    utilisateur: str | None  # login; None for an automatic change
    motif: str | None


@router.get("/{rapport_id}/historique", responses={404: {"description": "Rapport introuvable"}})
def historique_valeurs(
    rapport_id: int, session: Session = Depends(get_session), _u: CurrentUser = Depends(lecteur)
) -> list[ChangementValeur]:
    """History of the report's extracted values: who changed what, when and why."""
    r = _get(session, rapport_id)
    return [
        ChangementValeur(
            id=h.id,
            cree_le=h.cree_le.isoformat(timespec="seconds"),
            champ=h.champ,
            champ_libelle=libelle_champ(h.champ),
            ancienne_valeur=h.ancienne_valeur,
            nouvelle_valeur=h.nouvelle_valeur,
            source=m.SourceChangement(h.source),
            utilisateur=h.utilisateur.login if h.utilisateur else None,
            motif=h.motif,
        )
        for h in lister_historique(session, r.id)
    ]


class PassageRapport(BaseModel):
    """A passage of a report's text, cited by the assistant (issue #156): the screen opens the
    report on its page and frames its zones."""

    id: int
    rapport_id: int
    page: int
    texte: str
    zones: list[Zone]  # empty for a Word document (no positions)


@router.get(
    "/{rapport_id}/passages/{passage_id}",
    responses={404: {"description": "Rapport ou passage introuvable"}},
)
def passage(
    rapport_id: int,
    passage_id: int,
    session: Session = Depends(get_session),
    _u: CurrentUser = Depends(lecteur),
) -> PassageRapport:
    """One passage of the report (a reader may open every document, so every passage)."""
    r = _get(session, rapport_id)
    p = session.get(m.Passage, passage_id)
    if p is None or p.rapport_id != r.id:
        # Passages are rebuilt at each extraction: an old link may point to a removed one.
        raise HTTPException(
            404,
            f"Ce passage n'existe plus dans le rapport n° {rapport_id} "
            "(le document a peut-être été extrait de nouveau).",
        )
    return PassageRapport(
        id=p.id,
        rapport_id=p.rapport_id,
        page=p.page,
        texte=p.texte,
        zones=[Zone.model_validate(z) for z in p.zones or []],
    )


@router.get("/{rapport_id}/document")
def document(
    rapport_id: int, session: Session = Depends(get_session), _u: CurrentUser = Depends(lecteur)
) -> FileResponse:
    """The original file with its real type: a PDF opens in the browser, a .docx downloads."""
    r = _get(session, rapport_id)
    path = Path(r.chemin_stockage)
    if not path.exists():
        raise HTTPException(404, "Fichier source introuvable sur le disque.")
    fmt = format_document(r)
    return FileResponse(
        path,
        media_type=MEDIA_TYPES[fmt],
        filename=nom_telechargement(r),
        content_disposition_type="inline" if fmt == "pdf" else "attachment",
    )


@router.get(
    "/{rapport_id}/liasse",
    response_class=FileResponse,
    responses={200: {"content": {"application/pdf": {}}}},
)
def document_liasse(
    rapport_id: int, session: Session = Depends(get_session), _u: CurrentUser = Depends(lecteur)
) -> FileResponse:
    """The whole bundle the report was split from (PDF, opened in the browser)."""
    r = _get(session, rapport_id)
    if r.liasse is None:
        raise HTTPException(404, f"Le rapport n° {rapport_id} n'est pas issu d'une liasse.")
    path = Path(r.liasse.chemin_stockage)
    if not path.exists():
        raise HTTPException(404, "Fichier de la liasse introuvable sur le disque.")
    return FileResponse(
        path,
        media_type="application/pdf",
        filename=r.liasse.fichier_source,
        content_disposition_type="inline",
    )


def pages_du_rapport(r: m.Rapport) -> int | None:
    """Pages of the stored PDF; None for a Word document or a missing file."""
    path = Path(r.chemin_stockage)
    if format_document(r) != "pdf" or not path.exists():
        return None
    return nb_pages(path)


@router.get(
    "/{rapport_id}/pages/{numero}",
    response_class=Response,
    responses={200: {"content": {"image/png": {}}}, 304: {"description": "Image inchangée"}},
)
def page(
    rapport_id: int,
    numero: int,
    largeur: int = Query(
        LARGEUR_DEFAUT, description=f"Largeur en pixels, plafonnée à {LARGEUR_MAX}"
    ),
    if_none_match: str | None = Header(None),
    session: Session = Depends(get_session),
    _u: CurrentUser = Depends(lecteur),
) -> Response:
    """Page ``numero`` (from 1) of the PDF as a PNG, to draw the value zones over it (#105).

    The stored file never changes (its name is its SHA-256), so the image is cached by the
    browser and identified by an ETag made of the fingerprint, the page and the width.
    """
    r = _get(session, rapport_id)
    if format_document(r) != "pdf":
        raise HTTPException(404, "Un document Word n'a pas de page à afficher.")
    path = Path(r.chemin_stockage)
    if not path.exists():
        raise HTTPException(404, "Fichier source introuvable sur le disque.")
    largeur = min(max(largeur, LARGEUR_MIN), LARGEUR_MAX)
    etag = f'"{r.empreinte_sha256}-{numero}-{largeur}"'
    cache = {"ETag": etag, "Cache-Control": "private, max-age=86400"}
    if if_none_match == etag:
        return Response(status_code=304, headers=cache)
    png = rendre_page(path, numero, largeur)
    if png is None:
        raise HTTPException(404, f"Le document n'a pas de page {numero}.")
    return Response(png, media_type="image/png", headers=cache)


# Older address, kept so existing links keep working: same file, same real type.
@router.get("/{rapport_id}/pdf", include_in_schema=False)
def pdf(
    rapport_id: int, session: Session = Depends(get_session), u: CurrentUser = Depends(lecteur)
) -> FileResponse:
    return document(rapport_id, session, u)


class TexteRapport(BaseModel):
    """Text read from the document (PDF or Word); empty before extraction."""

    texte: str
    ocr: bool


@router.get("/{rapport_id}/texte")
def texte(
    rapport_id: int, session: Session = Depends(get_session), _u: CurrentUser = Depends(lecteur)
) -> TexteRapport:
    r = _get(session, rapport_id)
    return TexteRapport(texte=r.texte_pdf or "", ocr=r.ocr_utilise)
