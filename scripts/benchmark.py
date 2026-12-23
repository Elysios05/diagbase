"""Benchmark DiagBase on the synthetic demo PDFs and publish docs/resultats.md.

Usage : python scripts/benchmark.py [--domaine CODE ...] [--n 200] [--n-vitrine 30] [--seed 42]
                                [--reel] [--n-reel 20] [--docx-ratio 0.15] [--liasses 10]
                                [--scans-abimes 20] [--sans-reference]

Sans --domaine, tous les domaines du registre sont mesurés (l'immobilier en premier). --n est le
nombre de documents du domaine phare (l'immobilier), --n-vitrine celui de chaque vitrine. Les
liasses et les scans abîmés ne concernent que les domaines qui les déclarent.
"""

from __future__ import annotations

import argparse
import logging
from pathlib import Path

from diagbase.benchmark import N_VITRINE, markdown_domaines, ordered_domains, run_domaines
from diagbase.domaines import DOMAINES

ROOT = Path(__file__).resolve().parent.parent


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--domaine",
        action="append",
        choices=list(DOMAINES),
        help="domaine à mesurer (répétable ; défaut : tous)",
    )
    parser.add_argument("--n", type=int, default=200, help="documents de l'immobilier")
    parser.add_argument(
        "--n-vitrine",
        type=int,
        default=N_VITRINE,
        help=f"documents de chaque vitrine (défaut : {N_VITRINE})",
    )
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
    parser.add_argument(
        "--sans-reference",
        action="store_true",
        help="ne charger aucune référence : les registres partent vides et s'apprennent en revue",
    )
    parser.add_argument("--travail", type=Path, default=ROOT / "var" / "benchmark")
    parser.add_argument("--sortie", type=Path, default=ROOT / "docs" / "resultats.md")
    args = parser.parse_args()
    logging.basicConfig(level=logging.WARNING)
    domaines = ordered_domains(args.domaine)
    rapports = run_domaines(
        args.travail,
        domaines,
        n_vitrine=args.n_vitrine,
        n=args.n,
        seed=args.seed,
        reel=args.reel,
        n_reel=args.n_reel,
        docx_ratio=args.docx_ratio,
        liasses=args.liasses,
        scans_abimes=args.scans_abimes,
        sans_reference=args.sans_reference,
    )
    args.sortie.parent.mkdir(parents=True, exist_ok=True)
    restricted = domaines != ordered_domains()
    args.sortie.write_text(markdown_domaines(rapports, restricted), encoding="utf-8")
    duree = sum(r.duree_s for r in rapports)
    print(f"{args.sortie} écrit ({', '.join(domaines)} ; {duree:.0f} s)")


if __name__ == "__main__":
    main()
