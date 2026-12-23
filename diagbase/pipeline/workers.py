"""Idempotent workers. Each one handles a single state and claims its reports atomically.

Claiming uses ``SELECT … FOR UPDATE SKIP LOCKED`` on PostgreSQL (ignored by SQLite, where a
compare-and-set ``UPDATE … WHERE statut = …`` guarantees a report is processed only once).
"""

from __future__ import annotations

import contextlib
import copy
import logging
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import timedelta
from pathlib import Path
from typing import Any

from pydantic import BaseModel
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session, sessionmaker

from diagbase import models as m
from diagbase import passages
from diagbase.config import Settings, get_settings
from diagbase.domaines import domain_of_type
from diagbase.extraction import service as extraction_service
from diagbase.extraction.champs import StructureError, loads_tolerant
from diagbase.extraction.schemas import parse_extraction
from diagbase.historique import noter_changement, noter_differences
from diagbase.models import SourceChangement, Statut, utcnow
from diagbase.pipeline.arriere import claim_discovered, debit_max, extraction_budget
from diagbase.pipeline.reclassement import forced_type
from diagbase.pipeline.states import transition
from diagbase.quality.aliases import apply_aliases, get_path, set_path
from diagbase.quality.engine import ARBITRAGE_PREFIX, evaluate, record_history
from diagbase.webhooks import envoyer_en_attente

FORCE_MARKER = "__validation_forcee__"

log = logging.getLogger(__name__)
WORKER = "worker"


def claim_ids(session: Session, statut: Statut, limit: int = 20) -> list[int]:
    query = (
        select(m.Rapport.id)
        .where(m.Rapport.statut == statut.value)
        .order_by(m.Rapport.id)
        .limit(limit)
        .with_for_update(skip_locked=True)
    )
    return list(session.scalars(query).all())


def _cas(session: Session, rapport_id: int, source: Statut, target: Statut) -> bool:
    """Compare-and-set: move from ``source`` to ``target`` only if still in ``source``."""
    res = session.execute(
        update(m.Rapport)
        .where(m.Rapport.id == rapport_id, m.Rapport.statut == source.value)
        .values(statut=target.value, maj_le=utcnow(), extraction_debut=utcnow())
    )
    return bool(res.rowcount)  # type: ignore[attr-defined]


def _locked(session: Session, rapport_id: int, statut: Statut) -> m.Rapport | None:
    """Claim a report still in ``statut`` for this transaction.

    A conditional UPDATE comes first: on SQLite it takes the write lock (so two processes
    cannot both process the report); on PostgreSQL the row lock is held until commit.
    """
    res = session.execute(
        update(m.Rapport)
        .where(m.Rapport.id == rapport_id, m.Rapport.statut == statut.value)
        .values(maj_le=utcnow())
    )
    if not res.rowcount:  # type: ignore[attr-defined]
        session.rollback()
        return None
    return session.scalar(
        select(m.Rapport)
        .where(m.Rapport.id == rapport_id, m.Rapport.statut == statut.value)
        .execution_options(populate_existing=True)
    )


# --- DISCOVERED -> EXTRACTING -> EXTRACTED -------------------------------------------


def _fill_domain(rapport: m.Rapport, type_code: str | None) -> None:
    """Domain of the report not chosen at deposit: the domain of its detected type (P2-0b)."""
    if rapport.domaine is not None or type_code is None:
        return
    with contextlib.suppress(KeyError):  # a code no domain declares: left empty
        rapport.domaine = domain_of_type(type_code).code


def extract_one(sf: sessionmaker[Session], rapport_id: int, settings: Settings) -> bool:
    with sf() as session:
        if not _cas(session, rapport_id, Statut.DISCOVERED, Statut.EXTRACTING):
            return False
        rapport = session.get(m.Rapport, rapport_id)
        assert rapport is not None
        session.add(
            m.Journal(
                rapport_id=rapport_id,
                evenement="transition",
                etat_avant=Statut.DISCOVERED.value,
                etat_apres=Statut.EXTRACTING.value,
                acteur=WORKER,
                detail=f"tentative structure {rapport.retry_structure + 1}, "
                f"données {rapport.retry_donnees + 1}",
            )
        )
        path = Path(rapport.chemin_stockage)
        attempt = rapport.retry_structure + rapport.retry_donnees
        forced = forced_type(session, rapport_id)
        # Chosen at deposit (or filled by a previous extraction): the detection is limited to it.
        options: dict[str, Any] = {} if rapport.domaine is None else {"domaine": rapport.domaine}
        session.commit()

    # Long call outside any transaction: the watchdog recovers it if the worker dies.
    error: str | None = None
    try:
        if forced is not None:  # reclassified by a person (issue #37): no detection again
            options["type_force"] = forced
        outcome = extraction_service.run_extraction(path, settings, attempt, **options)
    except Exception as exc:  # technical failure -> handled as an unusable output
        log.exception("extraction failed for report %s", rapport_id)
        outcome = None
        error = f"échec de l'extraction : {exc}"
    # Words and text of the document for full-text search (issue #130); the extraction's cache
    # makes it a cheap re-read. Never fails the extraction.
    lecture = passages.lire_document(path, settings)

    with sf() as session:
        rapport = _locked(session, rapport_id, Statut.EXTRACTING)
        if rapport is None:  # reset by the watchdog meanwhile: drop the late result
            return False
        if outcome is not None:
            rapport.texte_pdf = outcome.texte
            rapport.ocr_utilise = outcome.ocr_utilise
            rapport.type_detecte = outcome.type_detecte
            _fill_domain(rapport, outcome.type_detecte)
            rapport.sortie_brute = outcome.sortie_brute
            # Where each value is written, framed in the review (issue #103); None for Word.
            # (the model types a zone as dict[str, float]; Zone is a TypedDict of the same shape)
            rapport.positions = outcome.positions  # type: ignore[assignment]
            rapport.tokens_entree += outcome.tokens_entree
            rapport.tokens_sortie += outcome.tokens_sortie
            rapport.cout_ia_estime += outcome.cout_estime
            rapport.message_erreur = None
        else:
            rapport.sortie_brute = None
            rapport.positions = None
            rapport.message_erreur = error
        rapport.extraction_debut = None
        passages.indexer_rapport(session, rapport_id, lecture)  # replaces the previous ones
        transition(session, rapport, Statut.EXTRACTED, WORKER, error)
        session.commit()
    return True


# --- EXTRACTED -> PARSED | DISCOVERED | REVIEW_REQUIRED ------------------------------


def parse_one(sf: sessionmaker[Session], rapport_id: int, settings: Settings) -> bool:
    with sf() as session:
        rapport = _locked(session, rapport_id, Statut.EXTRACTED)
        if rapport is None:
            return False
        try:
            if not rapport.sortie_brute:
                raise StructureError(rapport.message_erreur or "sortie IA vide")
            payload = loads_tolerant(rapport.sortie_brute)
            extraction = parse_extraction(payload)
        except StructureError as exc:
            rapport.retry_structure += 1
            rapport.message_erreur = f"structure invalide : {exc}"[:2000]
            target = (
                Statut.DISCOVERED
                if rapport.retry_structure < settings.max_retry_structure
                else Statut.REVIEW_REQUIRED
            )
            transition(
                session,
                rapport,
                target,
                WORKER,
                f"structure invalide (retry_structure={rapport.retry_structure})",
            )
            session.commit()
            return True
        brut = extraction.model_dump(mode="json")
        canonical, applied = apply_aliases(session, brut)
        _noter_extraction(session, rapport, brut, canonical, applied)
        rapport.json_extrait = canonical
        rapport.type_detecte = canonical["type_diagnostic"]
        _fill_domain(rapport, rapport.type_detecte)
        detail = "structure valide"
        if applied:
            detail += " ; alias appliqués : " + ", ".join(
                f"{a['champ']} « {a['variante']} » → « {a['canonique']} »" for a in applied
            )
        transition(session, rapport, Statut.PARSED, WORKER, detail)
        session.commit()
    return True


def _noter_extraction(
    session: Session,
    rapport: m.Rapport,
    brut: dict[str, Any],
    canonical: dict[str, Any],
    applied: list[dict[str, str]],
) -> None:
    """Value history (issue #131) of a successful parse.

    On an automatic retry, every value that differs from the previous extraction is noted
    (source ``relance``); then each alias that turned the value read by the AI into another
    one (source ``alias``). An aliased value equal to the previous one changed nothing.
    """
    precedent = rapport.json_extrait  # None on a first extraction or after a manual restart
    aliases = applied
    if precedent is not None:
        aliases = [
            a for a in applied if get_path(precedent, a["champ"]) != get_path(canonical, a["champ"])
        ]
        compare = copy.deepcopy(brut)
        for a in applied:
            if a not in aliases:
                set_path(compare, a["champ"], get_path(canonical, a["champ"]))
        noter_differences(
            session,
            rapport.id,
            precedent,
            compare,
            source=SourceChangement.RELANCE,
            utilisateur=None,
            motif="nouvelle extraction automatique",
        )
    for a in aliases:
        noter_changement(
            session,
            rapport.id,
            a["champ"],
            get_path(brut, a["champ"]),
            get_path(canonical, a["champ"]),
            source=SourceChangement.ALIAS,
            utilisateur=None,
            motif="alias appliqué à l'extraction",
        )


# --- PARSED -> VALIDATED | DISCOVERED | REVIEW_REQUIRED ------------------------------


def score_rapport(session: Session, rapport: m.Rapport, settings: Settings) -> bool:
    """(Re)compute the quality evaluation of a parsed report. Returns ``valide``."""
    assert rapport.json_extrait is not None
    extraction = parse_extraction(rapport.json_extrait)
    neutralisations = list(rapport.neutralisations or [])
    ev = evaluate(session, extraction, neutralisations, seuil=settings.quality_threshold)
    data = ev.to_dict()
    data["alias_version"] = session.scalar(select(func.max(m.Alias.id))) or 0
    valide = ev.valide
    if FORCE_MARKER in neutralisations:
        # Forced validation: arbitration errors are waived, technical ones are not.
        restantes = [b for b in ev.erreurs_bloquantes if not b.startswith(ARBITRAGE_PREFIX)]
        data["validation_forcee"] = True
        valide = not restantes
    rapport.evaluation = data
    rapport.score_qualite = ev.score
    record_history(session, rapport, ev)
    return valide


def validate_one(sf: sessionmaker[Session], rapport_id: int, settings: Settings) -> bool:
    with sf() as session:
        rapport = _locked(session, rapport_id, Statut.PARSED)
        if rapport is None:
            return False
        valide = score_rapport(session, rapport, settings)
        ev = rapport.evaluation or {}
        resume = (
            f"score {rapport.score_qualite}/100, {len(ev.get('erreurs_bloquantes', []))} "
            "erreur(s) bloquante(s)"
        )
        if valide:
            transition(session, rapport, Statut.VALIDATED, WORKER, resume)
        elif rapport.revu_par_humain:
            # Never re-extract a human-corrected report: that would discard the corrections.
            transition(session, rapport, Statut.REVIEW_REQUIRED, WORKER, resume + " (déjà revu)")
        else:
            rapport.retry_donnees += 1
            target = (
                Statut.DISCOVERED
                if rapport.retry_donnees < settings.max_retry_donnees
                else Statut.REVIEW_REQUIRED
            )
            transition(
                session,
                rapport,
                target,
                WORKER,
                f"{resume} (retry_donnees={rapport.retry_donnees})",
            )
        session.commit()
    return True


# --- VALIDATED -> COMMITTED | ERROR -------------------------------------------------


def commit_extraction(session: Session, rapport: m.Rapport, ex: BaseModel) -> str:
    """File ``ex`` through the domain of its type (registry). Returns the journal line."""
    # The JSON key ``type_diagnostic`` names the document type in every domain (docs/domaines.md).
    type_code = str(ex.type_diagnostic)  # type: ignore[attr-defined]
    return domain_of_type(type_code).commit.commit(session, rapport, ex)


def _expected_refusal(exc: BaseException) -> bool:
    """True for a planned refusal of a domain's commit (each domain defines ``VersementError``).

    Matched by class name so that loading the pipeline never loads the domains (docs/domaines.md).
    """
    return any(cls.__name__ == "VersementError" for cls in type(exc).__mro__)


def commit_one(sf: sessionmaker[Session], rapport_id: int, settings: Settings) -> bool:
    with sf() as session:
        rapport = _locked(session, rapport_id, Statut.VALIDATED)
        if rapport is None:
            return False
        try:
            with session.begin_nested():
                assert rapport.json_extrait is not None
                resume = commit_extraction(session, rapport, parse_extraction(rapport.json_extrait))
        except Exception as exc:
            if _expected_refusal(exc):
                # A business refusal is not a crash: one line, no traceback (issue #218).
                log.warning("commit refused for report %s: %s", rapport_id, exc)
            else:
                log.exception("commit failed for report %s", rapport_id)
            rapport.message_erreur = f"échec du versement : {exc}"[:2000]
            transition(session, rapport, Statut.ERROR, WORKER, rapport.message_erreur)
            session.commit()
            return True
        transition(session, rapport, Statut.COMMITTED, WORKER, resume)
        session.commit()
    return True


# --- Watchdog ----------------------------------------------------------------------


def watchdog(sf: sessionmaker[Session], settings: Settings) -> int:
    """Put back in the queue extractions stuck in EXTRACTING beyond the timeout."""
    limit = utcnow() - timedelta(seconds=settings.watchdog_timeout_s)
    count = 0
    with sf() as session:
        stuck = session.scalars(
            select(m.Rapport)
            .where(
                m.Rapport.statut == Statut.EXTRACTING.value,
                m.Rapport.extraction_debut < limit,
            )
            .with_for_update(skip_locked=True)
        ).all()
        for rapport in stuck:
            rapport.extraction_debut = None
            transition(
                session,
                rapport,
                Statut.DISCOVERED,
                "watchdog",
                f"extraction bloquée depuis plus de {settings.watchdog_timeout_s} s",
            )
            count += 1
        session.commit()
    return count


# --- Orchestration -----------------------------------------------------------------

Stage = Callable[[sessionmaker[Session], int, Settings], bool]
STAGES: list[tuple[Statut, Stage]] = [
    (Statut.VALIDATED, commit_one),
    (Statut.PARSED, validate_one),
    (Statut.EXTRACTED, parse_one),
    (Statut.DISCOVERED, extract_one),
]


@dataclass
class Bilan:
    traites: dict[str, int] = field(default_factory=dict)

    @property
    def total(self) -> int:
        return sum(self.traites.values())


def run_once(sf: sessionmaker[Session], settings: Settings | None = None, batch: int = 20) -> Bilan:
    settings = settings or get_settings()
    with sf() as session:
        settings = effective_settings(session, settings)
    bilan = Bilan()
    heartbeat(sf)
    watchdog(sf, settings)
    try:
        from diagbase.review.service import REJEU_ATTENTE_SECONDES, rejouer_alias_file

        rejoues = rejouer_alias_file(sf, settings, limite=batch, attente_s=REJEU_ATTENTE_SECONDES)
        if rejoues:
            bilan.traites["REJEU_ALIAS"] = rejoues
    except Exception:  # catch-up must never stop the pipeline
        log.exception("alias catch-up failed")
    # Downstream stages first: finish the work in flight before starting new extractions.
    for statut, stage in STAGES:
        with sf() as session:
            if statut is Statut.DISCOVERED:
                budget = extraction_budget(session, batch, debit_max(session))
                ids = claim_discovered(session, budget)
            else:
                ids = claim_ids(session, statut, batch)
            session.rollback()  # release row locks: each stage re-locks its own report
        for rid in ids:
            if stage(sf, rid, settings):
                bilan.traites[statut.value] = bilan.traites.get(statut.value, 0) + 1
    try:  # signed webhooks (issue #215); not counted in the bilan: a retry waits its turn
        envoyer_en_attente(sf)
    except Exception:  # a webhook must never stop the pipeline
        log.exception("webhook delivery failed")
    return bilan


def run_until_idle(
    sf: sessionmaker[Session], settings: Settings | None = None, max_rounds: int = 1000
) -> int:
    total = 0
    for _ in range(max_rounds):
        bilan = run_once(sf, settings)
        if bilan.total == 0:
            break
        total += bilan.total
    return total


HEARTBEAT_KEY = "worker_battement"


def heartbeat(sf: sessionmaker[Session]) -> None:
    """'Still running' signal, distinct from the health check."""
    with sf() as session:
        row = session.get(m.Parametre, HEARTBEAT_KEY) or m.Parametre(cle=HEARTBEAT_KEY, valeur="")
        row.valeur = utcnow().isoformat(timespec="seconds")
        row.maj_le = utcnow()
        session.add(row)
        session.commit()


def effective_settings(session: Session, settings: Settings) -> Settings:
    """Settings overridden by the administrator's runtime parameters."""
    row = session.get(m.Parametre, "seuil_qualite")
    if row is None:
        return settings
    return settings.model_copy(update={"quality_threshold": int(row.valeur)})
