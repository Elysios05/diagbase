"""Qualité: checks of the committed rows of the residential leases (``v_baux``)."""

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

FIELD_KINDS: dict[str, str] = {
    "loyer_hc": "loyer_bail",
    "charges": "loyer_bail",
    "depot_garantie": "montant_bail",
    "duree": "duree_bail",
    "surface": "surface_bail",
}


def values_match(a: Any, b: Any) -> bool:
    """Amounts to the cent, anything else equal once normalised; ``None`` never matches."""
    if a is None or b is None:
        return False
    if isinstance(b, int | float) and not isinstance(b, bool):
        try:
            return abs(float(a) - float(b)) <= 0.011
        except (TypeError, ValueError):
            return False
    return normalize_key(str(a)) == normalize_key(str(b))


def check_committed(session: Session, by_file: dict[str, dict[str, Any]]) -> dict[str, Score]:
    """Compare each row of the view with the canonical ground truth of its file."""
    scores: dict[str, Score] = defaultdict(Score)
    rows = session.execute(text("SELECT * FROM v_baux")).mappings().all()
    for row in rows:
        entry = by_file.get(row["fichier_source"])
        if entry is None:
            continue
        c = entry["canonique"]
        checks: dict[str, tuple[Any, Any]] = {
            "type_document": (row["type_document"], c["type_diagnostic"]),
            "bailleur": (row["bailleur"], c["bailleur"]["nom"]),
            "identifiant_bailleur": (row["identifiant_bailleur"], c["bailleur"]["identifiant"]),
            "adresse": (row["adresse"], c["logement"]["adresse"]),
            "date_effet": (str(row["date_effet"])[:10], c["date_effet"]),
            "date_fin": (str(row["date_fin"])[:10], entry["date_fin"]),
            "duree_mois": (row["duree_mois"], c["duree"]["valeur"]),
            "loyer_hc (€/mois)": (row["loyer_hc"], c["loyer_hc"]["valeur"]),
            "depot_garantie (€)": (row["depot_garantie"], c["depot_garantie"]["valeur"]),
            "nb_locataires": (row["nb_locataires"], len(c["locataires"])),
        }
        for name, (got, want) in checks.items():
            scores[name].add(values_match(got, want))
    return scores


REPORT = ReportTexts(
    committed_label="Baux",
    committed_intro="Baux versés",
    pairing="Les locataires sont appariés par leur nom.",
    review_reasons=(
        "Les baux en revue le sont pour une variante d'écriture d'un bailleur (désaccord avec la "
        "base de référence) ou un écart écrit dans le bail (dépôt de garantie, durée, forfait de "
        "charges, dates, loyer au m²) : tout écart est bloquant, un humain tranche."
    ),
    canonical=(
        "nom du bailleur de la référence, loyer ramené au mois et fin de bail calculés au versement"
    ),
    tolerance="Montants au centime près.",
    limits=(
        "Le mode mock connaît les deux mises en page du générateur : sa précision sur les PDF "
        "texte mesure surtout la chaîne (texte, routage, schéma, qualité), pas une IA.",
        LIMIT_MOCK_RETRIES,
        "Un écart écrit dans un bail (durée trop courte, dépôt trop élevé…) n'est jamais "
        "corrigé : le relecteur simulé ne tranche pas à la place d'un humain, le bail reste en "
        "revue. Les règles légales sont simplifiées, sans cas particuliers.",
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
