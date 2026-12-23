"""``diagbase mcp`` (issue #216): serve over stdio, or manage the personal tokens.

- ``diagbase mcp``: MCP server over stdio for a local AI client; the token is read from the
  ``DIAGBASE_MCP_JETON`` environment variable (never from the command line, where other users of
  the machine could read it);
- ``diagbase mcp jeton creer --login L --admin A --libelle "…" [--jours N]``: prints the token,
  once;
- ``diagbase mcp jeton lister [--login L]`` and ``diagbase mcp jeton revoquer ID --admin A``.
"""

from __future__ import annotations

import argparse
import os
import sys
from typing import Any

from diagbase.db import session_factory
from diagbase.mcp import sdk_disponible
from diagbase.mcp.jetons import (
    JOURS_DEFAUT,
    JetonError,
    creer_jeton,
    lister_jetons,
    revoquer_jeton,
)

VARIABLE_JETON = "DIAGBASE_MCP_JETON"
SANS_SDK = (
    'Le serveur MCP demande l\'extra « mcp » : pip install -e ".[mcp]" (ou uv pip install …).'
)


def ajouter_parser(sub: Any) -> None:
    """Add ``mcp`` and its ``jeton`` subcommands to the main parser's subparsers."""
    p = sub.add_parser("mcp", help="serveur MCP (stdio) et jetons personnels")
    actions = p.add_subparsers(dest="mcp_cmd")
    j = actions.add_parser("jeton", help="jetons personnels du serveur MCP (administrateur)")
    jetons = j.add_subparsers(dest="jeton_cmd", required=True)
    c = jetons.add_parser("creer", help="crée un jeton et l'affiche une seule fois")
    c.add_argument("--login", required=True, help="compte qui utilisera le jeton")
    c.add_argument("--admin", required=True, help="administrateur qui crée le jeton")
    c.add_argument("--libelle", required=True, help="ex. « Claude Desktop, poste de Marie »")
    duree = c.add_mutually_exclusive_group()
    duree.add_argument(
        "--jours",
        type=int,
        default=JOURS_DEFAUT,
        help=f"durée de validité (défaut : {JOURS_DEFAUT} jours)",
    )
    duree.add_argument(
        "--sans-expiration",
        dest="jours",
        action="store_const",
        const=None,
        help="jeton valable jusqu'à sa révocation",
    )
    li = jetons.add_parser("lister", help="liste les jetons (jamais le jeton lui-même)")
    li.add_argument("--login", default=None)
    r = jetons.add_parser("revoquer", help="révoque un jeton immédiatement")
    r.add_argument("id", type=int)
    r.add_argument("--admin", required=True)


def run_cli(args: argparse.Namespace) -> int:
    if getattr(args, "mcp_cmd", None) != "jeton":
        if not sdk_disponible():
            print(SANS_SDK, file=sys.stderr)
            return 2
        jeton = os.environ.get(VARIABLE_JETON, "").strip()
        if not jeton:
            print(
                f"Indiquez votre jeton personnel dans la variable {VARIABLE_JETON}.",
                file=sys.stderr,
            )
            return 2
        from diagbase.mcp.serveur import lancer_stdio

        lancer_stdio(jeton)
        return 0
    with session_factory()() as session:
        try:
            if args.jeton_cmd == "creer":
                jeton, info = creer_jeton(
                    session, args.login, args.libelle, args.admin, jours=args.jours
                )
                session.commit()
                echeance = info.expire_le or "jamais (révocable)"
                print(f"Jeton n° {info.id} pour « {info.login} » ({info.libelle}).")
                print(f"Expire : {echeance}. Conservez-le : il ne sera plus affiché.")
                print(jeton)
            elif args.jeton_cmd == "lister":
                for i in lister_jetons(session, args.login):
                    etat = "révoqué" if i.revoque_le else f"expire {i.expire_le or 'jamais'}"
                    vu = i.derniere_utilisation or "jamais utilisé"
                    print(f"{i.id}\t{i.login}\t{i.prefixe}…\t{i.libelle}\t{etat}\t{vu}")
            else:
                info = revoquer_jeton(session, args.id, args.admin)
                session.commit()
                print(f"Jeton n° {info.id} ({info.login}, {info.libelle}) révoqué.")
        except JetonError as exc:
            print(str(exc), file=sys.stderr)
            return 1
    return 0
