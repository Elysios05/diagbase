"""Load the synthetic demo data: generate PDFs, load the reference registry, run the pipeline.

Idempotent: does nothing if reports already exist (unless ``force``).
"""

from __future__ import annotations

import logging
import shutil
from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from diagbase import models as m
from diagbase.bootstrap import ensure_demo_users, load_reference, sync_referentiel
from diagbase.config import Settings, get_settings
from diagbase.db import session_factory
from diagbase.doublons_diagnostiqueurs import detecter_doublons
from diagbase.pipeline.depot import DepotRefuse, deposit
from diagbase.pipeline.workers import run_until_idle

log = logging.getLogger(__name__)

# Bundles of the demo: a few PDFs holding several diagnostics, split at deposit (issue #107).
DEMO_LIASSES = 5
# Domain whose generator writes the demo set (phase 1: the only one in the registry).
DEMO_DOMAIN = "immobilier"


def ajouter_doublons_diagnostiqueurs(session: Session, nb: int = 3) -> int:
    """Create ``nb`` look-alike diagnosticians so the duplicate screen has something to show.

    Deterministic: the first ``nb`` diagnosticians (by id) that have a certifying body and at
    least two diagnostics each get a twin. The twin has a fictitious certification number
    (``<number>-B``), the same name written in capitals, the same body, and takes over the
    latest diagnostic. Does nothing if duplicates already exist. Caller commits."""
    if detecter_doublons(session):
        return 0
    nombres = dict(
        session.execute(
            select(m.Diagnostic.diagnostiqueur_id, func.count()).group_by(
                m.Diagnostic.diagnostiqueur_id
            )
        ).all()
    )
    candidats = session.scalars(
        select(m.Diagnostiqueur)
        .where(m.Diagnostiqueur.organisme_certificateur.is_not(None))
        .order_by(m.Diagnostiqueur.id)
    )
    crees = 0
    for original in list(candidats):
        if crees >= nb:
            break
        if nombres.get(original.id, 0) < 2:
            continue
        jumeau = m.Diagnostiqueur(
            raison_sociale=original.raison_sociale.upper(),
            numero_certification=f"{original.numero_certification}-B",
            organisme_certificateur=original.organisme_certificateur,
        )
        session.add(jumeau)
        session.flush()
        dernier = session.scalar(
            select(m.Diagnostic)
            .where(m.Diagnostic.diagnostiqueur_id == original.id)
            .order_by(m.Diagnostic.id.desc())
        )
        if dernier is not None:
            dernier.diagnostiqueur_id = jumeau.id
        crees += 1
    session.flush()
    return crees


def seed_demo(
    n: int = 200,
    seed: int = 42,
    settings: Settings | None = None,
    force: bool = False,
    run_pipeline: bool = True,
    source: Path | None = None,
    n_liasses: int = DEMO_LIASSES,
) -> dict[str, int]:
    """``source``: a directory already produced by the generator (e.g. at image build time).

    ``n_liasses``: bundles (several diagnostics in one PDF) generated and deposited too; the
    deposit splits each of them into one report per diagnostic. With ``source``, the bundles
    already in ``source/liasses`` are used, if any."""
    from diagbase.demo.resultat import DEFAULT_DOCX_RATIO
    from diagbase.domaines import get_domain

    generate = get_domain(DEMO_DOMAIN).demo.generate

    settings = settings or get_settings()
    sf = session_factory()
    with sf() as session:
        sync_referentiel(session)
        ensure_demo_users(session)
        session.commit()
        existing = session.scalar(select(func.count()).select_from(m.Rapport)) or 0
        if existing and not force:
            log.info("données de démo déjà présentes (%s rapports)", existing)
            return {"rapports": existing, "deposes": 0}

    if source is not None and (source / "pdf").is_dir():
        out = source
    else:
        out = settings.data_dir / "demo"
        if out.exists():
            shutil.rmtree(out)
        generate(
            out,
            n=n,
            seed=seed,
            docx_ratio=DEFAULT_DOCX_RATIO,
            n_doublons=None,
            n_liasses=n_liasses,
        )
    with sf() as session:
        load_reference(session, out / "reference")
        session.commit()
    settings.reference_dir.mkdir(parents=True, exist_ok=True)
    for csv_file in (out / "reference").glob("*.csv"):
        target = settings.reference_dir / csv_file.name
        if target.resolve() != csv_file.resolve():
            shutil.copy(csv_file, target)

    deposes = 0
    reports = sorted(p for p in Path(out / "pdf").iterdir() if p.suffix in {".pdf", ".docx"})
    for report in reports:
        with sf() as session:
            try:
                deposit(session, report.name, report.read_bytes(), "demo", settings)
                session.commit()
                deposes += 1
            except DepotRefuse as exc:
                log.warning("%s", exc)
    liasses = rapports_liasses = 0
    liasse_dir = out / "liasses"
    for bundle in sorted(liasse_dir.glob("*.pdf")) if liasse_dir.is_dir() else []:
        with sf() as session:
            try:
                res = deposit(session, bundle.name, bundle.read_bytes(), "demo", settings)
                session.commit()
                liasses += 1
                rapports_liasses += res.nb_rapports
            except DepotRefuse as exc:
                log.warning("%s", exc)
    traites = run_until_idle(sf, settings) if run_pipeline else 0
    doublons = 0
    if run_pipeline:
        with sf() as session:
            doublons = ajouter_doublons_diagnostiqueurs(session)
            session.commit()
    return {
        "rapports": deposes,
        "deposes": deposes,
        "etapes": traites,
        "diagnostiqueurs_doublons": doublons,
        "liasses": liasses,
        "rapports_liasses": rapports_liasses,
    }
