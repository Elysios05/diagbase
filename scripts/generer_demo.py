"""Génère le jeu de démonstration synthétique (PDF et Word fictifs, référence CSV, vérité terrain).

Usage : python scripts/generer_demo.py --out demo --n 200 --seed 42 [--liasses 10]
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from diagbase.demo.resultat import DEFAULT_DOCX_RATIO
from diagbase.domaines import get_domain

# Domain whose generator writes the demo set (phase 1: the only one in the registry).
DOMAINE = "immobilier"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Générateur de données de démo DiagBase")
    parser.add_argument("--out", default="demo", help="dossier de sortie (défaut : demo)")
    parser.add_argument("--n", type=int, default=200, help="nombre de rapports (défaut : 200)")
    parser.add_argument("--seed", type=int, default=42, help="graine aléatoire (défaut : 42)")
    parser.add_argument(
        "--word",
        type=float,
        default=DEFAULT_DOCX_RATIO,
        help=f"part des rapports écrits en .docx (défaut : {DEFAULT_DOCX_RATIO}, 0 = que des PDF)",
    )
    parser.add_argument(
        "--doublons",
        type=int,
        default=None,
        help="biens à l'adresse écrite de deux façons (défaut : quelques-uns dès 30 rapports)",
    )
    parser.add_argument(
        "--liasses",
        type=int,
        default=0,
        help="liasses : PDF réunissant 2 à 5 diagnostics d'un même bien (défaut : 0)",
    )
    args = parser.parse_args(argv)
    start = time.perf_counter()
    result = get_domain(DOMAINE).demo.generate(
        args.out,
        n=args.n,
        seed=args.seed,
        docx_ratio=args.word,
        n_doublons=args.doublons,
        n_liasses=args.liasses,
    )
    print(json.dumps(result.stats, ensure_ascii=False, indent=2))
    print(
        f"{result.stats['total']} rapports générés dans {result.out_dir} "
        f"en {time.perf_counter() - start:.1f} s"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
