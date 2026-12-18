"""Command line: ``diagbase worker | init | demo | sauvegarde | restauration | purge-journal``."""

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


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    parser = argparse.ArgumentParser(prog="diagbase")
    sub = parser.add_subparsers(dest="cmd", required=True)
    w = sub.add_parser("worker", help="boucle des workers de la pipeline + dossier surveillé")
    w.add_argument("--once", action="store_true")
    sub.add_parser("init", help="migrations, référentiel, comptes de démo, base de référence")
    d = sub.add_parser("demo", help="charge les données de démo si la base est vide")
    d.add_argument("--n", type=int, default=200)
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
    args = parser.parse_args()
    if args.cmd == "worker":
        worker(args.once)
    elif args.cmd == "init":
        init()
    elif args.cmd == "demo":
        from diagbase.demo_seed import seed_demo

        print(seed_demo(n=args.n, source=args.source, run_pipeline=not args.sans_pipeline))
    elif args.cmd in ("sauvegarde", "restauration", "purge-journal"):
        from diagbase import sauvegarde

        raise SystemExit(sauvegarde.run_cli(args))
    elif args.cmd == "passages":
        from diagbase import passages

        raise SystemExit(passages.run_cli(args))


if __name__ == "__main__":  # pragma: no cover
    main()
