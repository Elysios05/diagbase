"""Compare two benchmark reports (``docs/resultats.md``), ignoring the "Généré le …" line
and wall-clock durations ("en 51.9 s"), which change at every run.

Phase 1 of the domains refactoring (issue #137) must leave the benchmark unchanged:

    python scripts/benchmark.py --n 200 --seed 42 --liasses 10 --scans-abimes 20
    python scripts/compare_resultats.py avant.md docs/resultats.md

A report of several domains (issue #206) has one section per domain; ``--domaine CODE``
compares only that domain's section (its title read as a single-domain title), so the real
estate section can be checked against an older single-domain report:

    python scripts/compare_resultats.py --domaine immobilier avant.md docs/resultats.md

Exit code 0 when identical, 1 with a unified diff otherwise.
"""

from __future__ import annotations

import argparse
import difflib
import re
import sys
from pathlib import Path

PREFIXE_IGNORE = "Généré le "
TITRE = "# Résultats du benchmark"
# A wall-clock duration: "en 51.9 s", "en 171 s". Only the number is masked, so the rest of
# the line (statuses, retries) is still compared.
DUREE = re.compile(r"\ben \d+(?:[.,]\d+)? s\b")


def lignes_utiles(texte: str) -> list[str]:
    """Lines of a report, without the generation date line and with durations masked (both
    change at every run)."""
    return [
        DUREE.sub("en … s", ligne)
        for ligne in texte.splitlines()
        if not ligne.lstrip().startswith(PREFIXE_IGNORE)
    ]


def section(texte: str, libelle: str) -> str:
    """The section of the domain titled ``libelle`` in a report of several domains, with a
    single-domain title; a report without that section (single domain) is returned as is."""
    lignes = texte.splitlines()
    titre = f"{TITRE} — {libelle}"
    if titre not in lignes:
        return texte
    debut = lignes.index(titre)
    fin = next(
        (i for i in range(debut + 1, len(lignes)) if lignes[i].startswith("# ")), len(lignes)
    )
    return "\n".join([TITRE, *lignes[debut + 1 : fin]])


def comparer(avant: str, apres: str, noms: tuple[str, str] = ("avant", "après")) -> list[str]:
    """Unified diff of two reports (empty when they are identical apart from the date)."""
    return list(
        difflib.unified_diff(
            lignes_utiles(avant), lignes_utiles(apres), noms[0], noms[1], lineterm=""
        )
    )


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else None)
    p.add_argument("avant", type=Path)
    p.add_argument("apres", type=Path)
    p.add_argument("--domaine", default=None, help="ne compare que la section de ce domaine")
    a = p.parse_args(argv)
    avant = a.avant.read_text(encoding="utf-8")
    apres = a.apres.read_text(encoding="utf-8")
    if a.domaine:
        from diagbase.domaines import get_domain

        libelle = get_domain(a.domaine).libelle
        avant, apres = section(avant, libelle), section(apres, libelle)
    diff = comparer(avant, apres, (str(a.avant), str(a.apres)))
    if not diff:
        print("Résultats identiques (hors ligne « Généré le … » et durées).")
        return 0
    print("\n".join(diff))
    print(f"\nRésultats différents : {sum(1 for d in diff if d[:1] in '+-') - 2} ligne(s).")
    return 1


if __name__ == "__main__":
    sys.exit(main())
