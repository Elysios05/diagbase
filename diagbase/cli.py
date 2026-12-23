"""Command line: ``diagbase worker | init | demo | sauvegarde | restauration | purge-journal |
passages | mcp``."""

from __future__ import annotations

import argparse
import logging
import time
from pathlib import Path

from diagbase.config import get_settings
from diagbase.db import session_factory


def worker(once: bool = False) -> None:
    from diagbase.pipeline.depot import scan_inbox
    from diagbase.pipeline.workers import run_once

    settings = get_settings()
    sf = session_factory()
    log = logging.getLogger("diagbase.worker")
    log.info("worker démarré (fournisseur IA : %s)", settings.ai_provider)
    while True:
        for msg in scan_inbox(sf, settings):
            log.info(msg)
        bilan = run_once(sf, settings)
        if bilan.total:
            log.info("traités : %s", bilan.traites)
        if once:
            return
        if not bilan.total:
            time.sleep(settings.worker_poll_s)


def init() -> None:
    from diagbase.bootstrap import ensure_demo_users, load_reference, migrate, sync_referentiel
    from diagbase.domaines import DOMAINES

    settings = get_settings()
    migrate(settings.database_url)
    with session_factory()() as s:
        sync_referentiel(s)
        ensure_demo_users(s)
        if not all(d.reference.is_loaded(s) for d in DOMAINES.values()):
            load_reference(s, settings.reference_dir)
        s.commit()


def seed_vitrine(
    code: str,
    n: int = 30,
    seed: int = 42,
    run_pipeline: bool = True,
    source: Path | None = None,
) -> dict[str, int]:
    """Demo of one showcase domain: its generator (``DemoSpec``) writes ``n`` documents and
    its reference CSV files into ``<data_dir>/demo-<code>`` (or ``source/<code>`` when it
    holds them already), the domain's reference is loaded, the documents are deposited with
    that domain and go through the pipeline. Does nothing when the domain has reports."""
    import shutil

    from sqlalchemy import func, select

    from diagbase import models as m
    from diagbase.bootstrap import ensure_demo_users, sync_referentiel
    from diagbase.demo.resultat import DEFAULT_DOCX_RATIO
    from diagbase.domaines import get_domain
    from diagbase.pipeline.depot import DepotRefuse, deposit
    from diagbase.pipeline.workers import run_until_idle

    domain = get_domain(code)
    settings = get_settings()
    sf = session_factory()
    with sf() as session:
        sync_referentiel(session)
        ensure_demo_users(session)
        session.commit()
        existing = session.scalar(
            select(func.count()).select_from(m.Rapport).where(m.Rapport.domaine == code)
        )
    if existing:
        return {"rapports": int(existing), "deposes": 0}

    if source is not None and (source / code / "pdf").is_dir():
        out = source / code
    else:
        out = settings.data_dir / f"demo-{code}"
        if out.exists():
            shutil.rmtree(out)
        domain.demo.generate(out, n=n, seed=seed, docx_ratio=DEFAULT_DOCX_RATIO)
    with sf() as session:
        domain.reference.load(session, out / "reference")
        session.commit()
    # Kept with the other reference files, so that ``diagbase init`` can reload them.
    settings.reference_dir.mkdir(parents=True, exist_ok=True)
    for csv_file in (out / "reference").glob("*.csv"):
        target = settings.reference_dir / csv_file.name
        if target.resolve() != csv_file.resolve():
            shutil.copy(csv_file, target)

    deposes = 0
    documents = sorted(p for p in (out / "pdf").iterdir() if p.suffix in {".pdf", ".docx"})
    for document in documents:
        with sf() as session:
            try:
                deposit(session, document.name, document.read_bytes(), "demo", settings, code)
                session.commit()
                deposes += 1
            except DepotRefuse as exc:
                logging.getLogger(__name__).warning("%s", exc)
    etapes = run_until_idle(sf, settings) if run_pipeline else 0
    return {"rapports": deposes, "deposes": deposes, "etapes": etapes}


def demo(
    domaines: list[str] | None,
    n: int = 200,
    n_vitrine: int = 30,
    source: Path | None = None,
    run_pipeline: bool = True,
) -> dict[str, dict[str, int]]:
    """``diagbase demo``: the demo of each domain asked for (``tous``: every domain), in the
    order of the registry; ``n`` documents for real estate (``seed_demo``, unchanged), and
    ``n_vitrine`` for each showcase. ``None``: real estate only, as before the domains."""
    from diagbase.demo_seed import DEMO_DOMAIN, seed_demo
    from diagbase.domaines import DOMAINES

    asked = domaines or [DEMO_DOMAIN]
    codes = [c for c in DOMAINES if "tous" in asked or c in asked]
    out: dict[str, dict[str, int]] = {}
    for code in codes:
        if code == DEMO_DOMAIN:
            out[code] = seed_demo(n=n, source=source, run_pipeline=run_pipeline)
        else:
            out[code] = seed_vitrine(code, n_vitrine, source=source, run_pipeline=run_pipeline)
    return out


def main() -> None:
    from diagbase.domaines import DOMAINES

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    parser = argparse.ArgumentParser(prog="diagbase")
    sub = parser.add_subparsers(dest="cmd", required=True)
    w = sub.add_parser("worker", help="boucle des workers de la pipeline + dossier surveillé")
    w.add_argument("--once", action="store_true")
    sub.add_parser("init", help="migrations, référentiel, comptes de démo, base de référence")
    d = sub.add_parser("demo", help="charge les données de démo si la base est vide")
    d.add_argument(
        "--domaine",
        action="append",
        choices=[*DOMAINES, "tous"],
        help="démo de ce domaine (répétable ; « tous » : tous ; défaut : immobilier)",
    )
    d.add_argument("--n", type=int, default=200, help="documents de l'immobilier")
    d.add_argument("--n-vitrine", type=int, default=30, help="documents de chaque vitrine")
    d.add_argument("--source", type=Path, default=None, help="PDF déjà générés")
    d.add_argument("--sans-pipeline", action="store_true", help="déposer seulement")
    sv = sub.add_parser("sauvegarde", help="copie cohérente de la base (SQLite ou pg_dump)")
    sv.add_argument("--dossier", type=Path, default=None, help="défaut : <data_dir>/sauvegardes")
    rs = sub.add_parser("restauration", help="remet une sauvegarde à la place de la base")
    rs.add_argument("fichier", type=Path)
    rs.add_argument("--oui", action="store_true", help="confirme l'écrasement de la base")
    pj = sub.add_parser("purge-journal", help="supprime les vieilles entrées du journal")
    pj.add_argument(
        "--jours", type=int, default=None, help="défaut : DIAGBASE_JOURNAL_RETENTION_DAYS"
    )
    pj.add_argument("--simulation", action="store_true", help="compte sans supprimer")
    ps = sub.add_parser("passages", help="recherche plein texte : passages des documents")
    ps.add_argument("--reconstruire", action="store_true", help="recalcule tous les passages")
    ps.add_argument("--chercher", default=None, help="essaie une recherche (10 résultats)")
    from diagbase.mcp import cli as mcp_cli

    mcp_cli.ajouter_parser(sub)
    args = parser.parse_args()
    if args.cmd == "worker":
        worker(args.once)
    elif args.cmd == "init":
        init()
    elif args.cmd == "demo":
        bilans = demo(args.domaine, args.n, args.n_vitrine, args.source, not args.sans_pipeline)
        if args.domaine is None:
            print(next(iter(bilans.values())))
        else:
            for code, bilan in bilans.items():
                print(f"{code} : {bilan}")
    elif args.cmd in ("sauvegarde", "restauration", "purge-journal"):
        from diagbase import sauvegarde

        raise SystemExit(sauvegarde.run_cli(args))
    elif args.cmd == "passages":
        from diagbase import passages

        raise SystemExit(passages.run_cli(args))
    elif args.cmd == "mcp":
        raise SystemExit(mcp_cli.run_cli(args))


if __name__ == "__main__":  # pragma: no cover
    main()
