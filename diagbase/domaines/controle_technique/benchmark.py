"""Qualité: checks of the committed rows of the roadworthiness tests
(``v_controles_techniques``)."""

from __future__ import annotations

from collections import defaultdict
from typing import Any

from sqlalchemy import text
from sqlalchemy.orm import Session

from diagbase.benchmark_domaine import BenchmarkSpec, Score
from diagbase.normalisation import normalize_key

FIELD_KINDS: dict[str, str] = {"kilometrage": "distance"}
KM_TOLERANCE = 0.5


def values_match(a: Any, b: Any) -> bool:
    """Numbers to half a kilometre, anything else equal once normalised; ``None`` matches
    only ``None`` (a validity left unknown on purpose is a right answer)."""
    if a is None or b is None:
        return a is None and b is None
    if isinstance(b, int | float) and not isinstance(b, bool):
        try:
            return abs(float(a) - float(b)) <= KM_TOLERANCE
        except (TypeError, ValueError):
            return False
    return normalize_key(str(a)) == normalize_key(str(b))


def _date(value: Any) -> str | None:
    return None if value is None else str(value)[:10]


def check_committed(session: Session, by_file: dict[str, dict[str, Any]]) -> dict[str, Score]:
    """Compare each row of the view with the canonical ground truth of its file."""
    scores: dict[str, Score] = defaultdict(Score)
    rows = session.execute(text("SELECT * FROM v_controles_techniques")).mappings().all()
    for row in rows:
        entry = by_file.get(row["fichier_source"])
        if entry is None:
            continue
        c = entry["canonique"]
        checks: dict[str, tuple[Any, Any]] = {
            "type_document": (row["type_document"], c["type_diagnostic"]),
            "immatriculation": (row["immatriculation"], c["vehicule"]["immatriculation"]),
            "vin": (row["vin"], c["vehicule"]["vin"]),
            "date_controle": (_date(row["date_controle"]), c["date_controle"]),
            "resultat": (row["resultat"], c["resultat"]["verdict"]),
            "kilometrage (km)": (row["kilometrage"], c["vehicule"]["kilometrage"]["valeur"]),
            "centre": (row["centre"], c["centre"]["raison_sociale"]),
            "numero_agrement": (row["numero_agrement"], c["centre"]["numero_agrement"]),
            "nb_defaillances": (row["nb_defaillances"], len(c["resultat"]["defaillances"])),
            "date_validite": (_date(row["date_validite"]), entry["date_validite"]),
        }
        for name, (got, want) in checks.items():
            scores[name].add(values_match(got, want))
    return scores


BENCHMARK = BenchmarkSpec(field_kinds=FIELD_KINDS, check_committed=check_committed)
