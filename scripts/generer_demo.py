"""Génère le jeu de démonstration synthétique (PDF fictifs, référence CSV, vérité terrain).

Usage : python scripts/generer_demo.py --out demo --n 200 --seed 42
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from diagbase.demo.generator import generate


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Générateur de données de démo DiagBase")
    parser.add_argument("--out", default="demo", help="dossier de sortie (défaut : demo)")
    parser.add_argument("--n", type=int, default=200, help="nombre de PDF (défaut : 200)")
    parser.add_argument("--seed", type=int, default=42, help="graine aléatoire (défaut : 42)")
    args = parser.parse_args(argv)
    start = time.perf_counter()
    result = generate(args.out, n=args.n, seed=args.seed)
    print(json.dumps(result.stats, ensure_ascii=False, indent=2))
    print(
        f"{result.stats['total']} PDF générés dans {result.out_dir} "
        f"en {time.perf_counter() - start:.1f} s"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
