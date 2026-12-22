"""Qualité: checks of the committed rows of the roadworthiness tests
(``v_controles_techniques``)."""

from __future__ import annotations

from collections import defaultdict
from typing import Any

from sqlalchemy import text
from sqlalchemy.orm import Session

from diagbase.benchmark_domaine import (
    LIMIT_DATA_RETRIES,
    LIMIT_MOCK_RETRIES,
    LIMIT_PERFECT_REVIEWER,
    BenchmarkSpec,
    ReportTexts,
    Score,
)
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


REPORT = ReportTexts(
    committed_label="Contrôles",
    committed_intro="Contrôles versés",
    pairing="Les défaillances sont appariées par leur code (`D01`…).",
    review_reasons=(
        "Les contrôles en revue le sont pour une variante d'écriture d'un centre (désaccord avec "
        "la base de référence) ou un écart écrit dans le procès-verbal (verdict et défaillances, "
        "dates, n° d'agrément, VIN) : tout écart est bloquant, un humain tranche."
    ),
    canonical=(
        "raison sociale du centre de la référence, validité calculée par la règle écrite, "
        "inconnue si elle ne peut pas l'être"
    ),
    tolerance="Kilométrage à 0,5 km près.",
    limits=(
        "Le mode mock connaît les deux mises en page du générateur : sa précision sur les PDF "
        "texte mesure surtout la chaîne (texte, routage, schéma, qualité), pas une IA.",
        LIMIT_MOCK_RETRIES,
        "Un écart écrit dans un procès-verbal (verdict incohérent avec les défaillances…) "
        "n'est jamais corrigé : le relecteur simulé ne tranche pas à la place d'un humain, le "
        "contrôle reste en revue. Un kilométrage incohérent avec un contrôle déjà versé du même "
        "véhicule est refusé au versement (rapport en erreur).",
        LIMIT_DATA_RETRIES,
        LIMIT_PERFECT_REVIEWER,
    ),
)

BENCHMARK = BenchmarkSpec(
    field_kinds=FIELD_KINDS,
    check_committed=check_committed,
    values_match=values_match,
    report=REPORT,
)
