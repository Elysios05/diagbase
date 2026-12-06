"""Load the synthetic demo data: generate PDFs, load the reference registry, run the pipeline.

Idempotent: does nothing if reports already exist (unless ``force``).
"""

from __future__ import annotations

import logging
import shutil
from pathlib import Path

from sqlalchemy import func, select

from diagbase import models as m
from diagbase.bootstrap import ensure_demo_users, load_reference, sync_referentiel
from diagbase.config import Settings, get_settings
from diagbase.db import session_factory
from diagbase.pipeline.depot import DepotRefuse, deposit
from diagbase.pipeline.workers import run_until_idle

log = logging.getLogger(__name__)


def seed_demo(
    n: int = 200,
    seed: int = 42,
    settings: Settings | None = None,
    force: bool = False,
    run_pipeline: bool = True,
    source: Path | None = None,
) -> dict[str, int]:
    """``source``: a directory already produced by the generator (e.g. at image build time)."""
    from diagbase.demo.generator import DEFAULT_DOCX_RATIO, generate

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
        generate(out, n=n, seed=seed, docx_ratio=DEFAULT_DOCX_RATIO, n_doublons=None)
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
    traites = run_until_idle(sf, settings) if run_pipeline else 0
    return {"rapports": deposes, "deposes": deposes, "etapes": traites}
