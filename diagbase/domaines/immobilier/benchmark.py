"""Qualité: checks of the committed rows of the real estate domain (moved from
:mod:`diagbase.benchmark` in P1-9)."""

from __future__ import annotations

from collections import defaultdict
from typing import Any

from sqlalchemy import text
from sqlalchemy.orm import Session

from diagbase.benchmark_domaine import BenchmarkSpec, Score
from diagbase.normalisation import normalize_key
from diagbase.unites import UnknownUnit, to_canonical

FIELD_KINDS: dict[str, str] = {
    "consommation_energie": "energie_surfacique",
    "emissions_ges": "ges_surfacique",
    "concentration_max": "plomb_surfacique",
    "surface": "surface",
}


def values_match(a: Any, b: Any) -> bool:
    """Numbers within 5 %, anything else equal once normalised; ``None`` never matches."""
    if a is None or b is None:
        return False
    try:
        return abs(float(a) - float(b)) <= 0.05 * max(abs(float(b)), 1)
    except (TypeError, ValueError):
        return normalize_key(str(a)) == normalize_key(str(b))


def check_committed(session: Session, by_file: dict[str, dict[str, Any]]) -> dict[str, Score]:
    """Compare each row of the view with the canonical ground truth of its file."""
    scores: dict[str, Score] = defaultdict(Score)
    rows = session.execute(text("SELECT * FROM v_diagnostics_complets")).mappings().all()
    for row in rows:
        entry = by_file.get(row["fichier_source"])
        if entry is None:
            continue
        c = entry["canonique"]
        res = c.get("resultat", {})
        checks: dict[str, tuple[Any, Any]] = {
            "type_diagnostic": (row["type_diagnostic"], c["type_diagnostic"]),
            "date_visite": (str(row["date_visite"])[:10], c["date_visite"]),
            "bien.ville": (row["ville"], c["bien"]["ville"]),
            "bien.adresse": (row["adresse"], c["bien"]["adresse"]),
            "diagnostiqueur": (row["diagnostiqueur"], c["diagnostiqueur"]["raison_sociale"]),
        }
        if c["type_diagnostic"] == "DPE":
            checks["classe_energie"] = (row["classe"], res.get("classe_energie"))
            cons = res.get("consommation_energie") or {}
            checks["consommation (kWh/m²/an)"] = (row["valeur"], cons.get("valeur"))
        if c["type_diagnostic"] == "PLOMB":
            cm = res.get("concentration_max") or {}
            try:
                want: Any = to_canonical(cm["valeur"], cm["unite"], "plomb_surfacique")[0]
            except (KeyError, TypeError, UnknownUnit):
                want = cm.get("valeur")
            checks["plomb (mg/cm²)"] = (row["valeur"], want)
        if c["type_diagnostic"] in ("ELECTRICITE", "GAZ"):
            pts = res.get("points_controle", [])
            checks["nb_anomalies"] = (
                row["nb_anomalies"],
                sum(1 for p in pts if p.get("resultat") == "ANOMALIE"),
            )
        for name, (got, want) in checks.items():
            scores[name].add(values_match(got, want) if want is not None else got is None)
    return scores


BENCHMARK = BenchmarkSpec(
    field_kinds=FIELD_KINDS,
    check_committed=check_committed,
    options=frozenset({"liasses", "scans_abimes"}),
)
