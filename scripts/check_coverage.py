"""Fail if the core (pipeline, quality, review, SQL guard) is covered below the threshold.

Run after ``pytest --cov``; reads the ``.coverage`` data file.
"""

from __future__ import annotations

import os
import sys

from coverage import Coverage

CORE = ("diagbase/pipeline/", "diagbase/quality/", "diagbase/review/", "diagbase/nlsql/guard.py")
THRESHOLD = 80.0


def main() -> int:
    cov = Coverage()
    cov.load()
    total_stmts = total_miss = 0
    for path in sorted(cov.get_data().measured_files()):
        rel = os.path.relpath(path).replace(os.sep, "/")
        if not rel.startswith(CORE):
            continue
        _, statements, _, missing, _ = cov.analysis2(path)
        total_stmts += len(statements)
        total_miss += len(missing)
        pct = 100 * (1 - len(missing) / len(statements)) if statements else 100.0
        print(f"{rel:45s} {pct:6.1f} %")
    if not total_stmts:
        print("aucune donnée de couverture pour le cœur : lancez pytest --cov d'abord")
        return 1
    core = 100 * (1 - total_miss / total_stmts)
    print(f"{'cœur':45s} {core:6.1f} % (seuil {THRESHOLD:.0f} %)")
    return 0 if core >= THRESHOLD else 1


if __name__ == "__main__":
    sys.exit(main())
