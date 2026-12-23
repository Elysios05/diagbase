"""Dashboard routes (SPEC §9, issues #23 and #56).

- ``GET /api/tableau-de-bord`` (Lecteur): volumes by state, automatic validation rate, review
  queue, estimated AI cost, worker heartbeat, and score drift alerts from ``quality/derive.py``.
- ``GET /api/pipeline/progression`` (Lecteur): pipeline progress from ``pipeline/arriere.py``
  and the current extraction cap.
- ``GET /api/admin/autotest`` and ``GET /api/admin/journal`` (Administrateur).

The response models only describe JSON that already existed (plus new keys): they give the
React screen its generated types.
"""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from diagbase import models as m
from diagbase import ops
from diagbase.api.domaines import FiltreDomaine
from diagbase.api.indicateurs import (
    IndicateurDomaine,
    JourActivite,
    activite_par_jour,
    indicateur_du_domaine,
)
from diagbase.auth import CurrentUser, admin, lecteur
from diagbase.config import get_settings
from diagbase.db import get_session
from diagbase.domaines import get_domain
from diagbase.pipeline.alerte import alert_delay_minutes, silent_workers
from diagbase.pipeline.arriere import debit_max, progression
from diagbase.pipeline.workers import effective_settings
from diagbase.quality.derive import SEUIL_POINTS, detecter_derives, points_depuis_base

router = APIRouter(prefix="/api", tags=["exploitation"])

FENETRE_DEBIT_MINUTES = 5


class ScoreJour(BaseModel):
    jour: str
    moyenne: float
    n: int


class StatsAlias(BaseModel):
    nombre: int
    utilisations: int


class AlerteDerive(BaseModel):
    """A drop of the mean score for a diagnostic type or a firm (``quality/derive.py``)."""

    dimension: Literal["type", "cabinet"]
    valeur: str
    moyenne_recente: float
    moyenne_precedente: float
    baisse_points: float
    n_recent: int
    n_precedent: int
    depuis: datetime
    jusqua: datetime
    message: str


class AlerteWorker(BaseModel):
    """A worker silent for longer than the delay (``pipeline/alerte.py``, issue #35)."""

    worker: str
    dernier_battement: datetime | None  # None = never seen (or unreadable heartbeat)
    silence_secondes: int | None
    message: str


class TableauDeBord(BaseModel):
    nb_rapports: int
    volumes: dict[str, int]
    en_cours: int
    termines: int
    valides_auto: int
    taux_validation_auto: float | None
    seuil_qualite: int
    file_de_revue: int
    plus_ancien_en_revue_jours: int | None
    cout_ia_total: float
    cout_ia_par_rapport: float | None
    # Age in seconds of the workers' last "still running" signal; None = never seen.
    worker_dernier_battement_s: int | None
    scores_par_jour: list[ScoreJour]
    scores_par_type: dict[str, float]
    diagnostics_par_type: dict[str, int]
    expirent_sous_90_jours: int
    alias: StatsAlias
    # Drift alerts per diagnostic type and per firm, biggest drop first.
    alertes_derive: list[AlerteDerive]
    seuil_derive_points: float
    # Silent workers (empty = all fine) and the delay used to decide it, in minutes.
    alertes_workers: list[AlerteWorker]
    alerte_worker_delai_minutes: int
    # Last 30 days, oldest first, empty days included (issue #231).
    activite: list[JourActivite]
    indicateur: IndicateurDomaine | None  # None for « Tous »


@router.get("/tableau-de-bord")
def tableau_de_bord(
    domaine: FiltreDomaine,
    session: Session = Depends(get_session),
    _u: CurrentUser = Depends(lecteur),
) -> TableauDeBord:
    """Dashboard of every domain, or of ``domaine`` only (reports, scores, aliases, drift).

    Workers and thresholds are shared by every domain: always the same."""
    data = ops.dashboard(session, domaine)
    data["seuil_qualite"] = effective_settings(session, get_settings()).quality_threshold
    points = points_depuis_base(session)
    if domaine:
        types = {t.code for t in get_domain(domaine).types}
        points = [p for p in points if p.type_diagnostic in types]
    data["alertes_derive"] = [a.to_dict() for a in detecter_derives(points)]
    data["seuil_derive_points"] = SEUIL_POINTS
    data["alertes_workers"] = [
        AlerteWorker(
            worker=a.worker,
            dernier_battement=a.dernier_battement,
            silence_secondes=a.silence_secondes,
            message=a.message,
        )
        for a in silent_workers(session)
    ]
    data["alerte_worker_delai_minutes"] = alert_delay_minutes(session)
    data["activite"] = activite_par_jour(session, domaine)
    data["indicateur"] = indicateur_du_domaine(session, domaine)
    return TableauDeBord.model_validate(data)


class ProgressionPipeline(BaseModel):
    par_etat: dict[str, int]
    total: int
    termines: int
    en_attente_humaine: int
    en_file: int
    debit_par_minute: float
    fenetre_minutes: int
    reste_minutes: float | None
    pourcentage: float
    # Administrator's cap on extractions started per minute; None = no cap.
    debit_max: int | None


@router.get("/pipeline/progression")
def progression_pipeline(
    session: Session = Depends(get_session), _u: CurrentUser = Depends(lecteur)
) -> ProgressionPipeline:
    p = progression(session, fenetre_minutes=FENETRE_DEBIT_MINUTES)
    return ProgressionPipeline(
        par_etat=p.par_etat,
        total=p.total,
        termines=p.termines,
        en_attente_humaine=p.en_attente_humaine,
        en_file=p.en_file,
        debit_par_minute=p.debit_par_minute,
        fenetre_minutes=FENETRE_DEBIT_MINUTES,
        reste_minutes=p.reste_minutes,
        pourcentage=p.pourcentage,
        debit_max=debit_max(session),
    )


class ControleAutotest(BaseModel):
    controle: str
    ok: bool
    detail: str


class Autotest(BaseModel):
    ok: bool
    controles: list[ControleAutotest]


@router.get("/admin/autotest")
def autotest(session: Session = Depends(get_session), _u: CurrentUser = Depends(admin)) -> Autotest:
    checks = ops.selftest(session, get_settings())
    return Autotest.model_validate({"ok": all(c["ok"] for c in checks), "controles": checks})


class EntreeJournal(BaseModel):
    id: int
    horodatage: str
    rapport_id: int | None
    evenement: str
    transition: str
    acteur: str
    detail: str | None


class JournalExploitation(BaseModel):
    entrees: list[EntreeJournal]


@router.get("/admin/journal")
def journal(
    limite: int = 200,
    rapport_id: int | None = None,
    session: Session = Depends(get_session),
    _u: CurrentUser = Depends(admin),
) -> JournalExploitation:
    q = select(m.Journal).order_by(m.Journal.id.desc()).limit(min(max(limite, 1), 2000))
    if rapport_id is not None:
        q = q.where(m.Journal.rapport_id == rapport_id)
    return JournalExploitation(
        entrees=[
            EntreeJournal(
                id=j.id,
                horodatage=j.horodatage.isoformat(timespec="seconds"),
                rapport_id=j.rapport_id,
                evenement=j.evenement,
                transition=j.transition,
                acteur=j.acteur,
                detail=j.detail,
            )
            for j in session.scalars(q).all()
        ]
    )
