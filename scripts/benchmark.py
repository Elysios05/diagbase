"""Benchmark DiagBase on the synthetic demo PDFs and publish docs/resultats.md.

Usage : python scripts/benchmark.py [--n 200] [--seed 42] [--reel] [--n-reel 20] [--docx-ratio 0.15]
                                [--liasses 10] [--scans-abimes 20]
"""

from __future__ import annotations

import argparse
import logging
from pathlib import Path

from diagbase.benchmark import run, to_markdown

ROOT = Path(__file__).resolve().parent.parent


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--n", type=int, default=200)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--reel", action="store_true", help="mesurer aussi un vrai modèle")
    parser.add_argument("--n-reel", type=int, default=20)
    parser.add_argument(
        "--docx-ratio", type=float, default=None, help="part de Word (défaut : démo)"
    )
    parser.add_argument(
        "--liasses", type=int, default=10, help="liasses mesurées à part (défaut : 10 ; 0 = aucune)"
    )
    parser.add_argument(
        "--scans-abimes",
        type=int,
        default=20,
        help="scans copiés en version abîmée, mesurés à part (défaut : 20 ; 0 = aucun)",
    )
    parser.add_argument("--travail", type=Path, default=ROOT / "var" / "benchmark")
    parser.add_argument("--sortie", type=Path, default=ROOT / "docs" / "resultats.md")
    args = parser.parse_args()
    logging.basicConfig(level=logging.WARNING)
    res = run(
        args.travail,
        n=args.n,
        seed=args.seed,
        reel=args.reel,
        n_reel=args.n_reel,
        docx_ratio=args.docx_ratio,
        liasses=args.liasses,
        scans_abimes=args.scans_abimes,
    )
    args.sortie.parent.mkdir(parents=True, exist_ok=True)
    args.sortie.write_text(to_markdown(res), encoding="utf-8")
    print(f"{args.sortie} écrit ({res.duree_s:.0f} s)")


if __name__ == "__main__":
    main()
