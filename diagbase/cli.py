"""Command line: ``diagbase worker | init | demo``."""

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
    from diagbase.models import RefBien

    settings = get_settings()
    migrate(settings.database_url)
    with session_factory()() as s:
        sync_referentiel(s)
        if settings.demo_accounts:
            ensure_demo_users(s)  # lecteur/relecteur/admin, password = login: demo only
        if s.query(RefBien).first() is None:
            load_reference(s, settings.reference_dir)
        s.commit()


def creer_compte(login: str, nom: str, role: str, mot_de_passe: str | None) -> None:
    """Create an account from the command line (first administrator of a fresh base)."""
    import getpass

    from diagbase.comptes import create_user
    from diagbase.models import Role

    pwd = mot_de_passe or getpass.getpass(f"Mot de passe provisoire pour {login} : ")
    with session_factory()() as s:
        create_user(s, login, nom, Role(role), pwd, "ligne-de-commande")
        s.commit()
    print(f"Compte {login} ({role}) créé ; mot de passe à changer à la première connexion.")


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    parser = argparse.ArgumentParser(prog="diagbase")
    sub = parser.add_subparsers(dest="cmd", required=True)
    w = sub.add_parser("worker", help="boucle des workers de la pipeline + dossier surveillé")
    w.add_argument("--once", action="store_true")
    sub.add_parser(
        "init",
        help="migrations, référentiel, base de référence (+ comptes de démo si "
        "DIAGBASE_DEMO_ACCOUNTS=true)",
    )
    c = sub.add_parser("creer-compte", help="crée un compte (ex. le premier administrateur)")
    c.add_argument("--login", required=True)
    c.add_argument("--nom", required=True)
    c.add_argument("--role", default="admin", choices=["lecteur", "relecteur", "admin"])
    c.add_argument("--mot-de-passe", default=None, help="sinon demandé au clavier")
    d = sub.add_parser("demo", help="charge les données de démo si la base est vide")
    d.add_argument("--n", type=int, default=200)
    d.add_argument("--source", type=Path, default=None, help="PDF déjà générés")
    d.add_argument("--sans-pipeline", action="store_true", help="déposer seulement")
    args = parser.parse_args()
    if args.cmd == "worker":
        worker(args.once)
    elif args.cmd == "init":
        init()
    elif args.cmd == "creer-compte":
        creer_compte(args.login, args.nom, args.role, args.mot_de_passe)
    elif args.cmd == "demo":
        from diagbase.demo_seed import seed_demo

        print(seed_demo(n=args.n, source=args.source, run_pipeline=not args.sans_pipeline))


if __name__ == "__main__":  # pragma: no cover
    main()
