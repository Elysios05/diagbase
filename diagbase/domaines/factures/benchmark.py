"""Qualité: checks of the committed rows of the supplier invoices (``v_factures``)."""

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
    "total_ht": "montant",
    "total_tva": "montant",
    "total_ttc": "montant",
    "prix_unitaire": "montant",
    "montant_ht": "montant",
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
    rows = session.execute(text("SELECT * FROM v_factures")).mappings().all()
    for row in rows:
        entry = by_file.get(row["fichier_source"])
        if entry is None:
            continue
        c = entry["canonique"]
        checks: dict[str, tuple[Any, Any]] = {
            "type_document": (row["type_document"], c["type_diagnostic"]),
            "numero": (row["numero"], c["numero"]),
            "date_facture": (str(row["date_facture"])[:10], c["date_facture"]),
            "fournisseur": (row["fournisseur"], c["fournisseur"]["raison_sociale"]),
            "identifiant_fournisseur": (
                row["identifiant_fournisseur"],
                c["fournisseur"]["identifiant"],
            ),
            "total_ht (€)": (row["total_ht"], c["total_ht"]["valeur"]),
            "total_tva (€)": (row["total_tva"], c["total_tva"]["valeur"]),
            "total_ttc (€)": (row["total_ttc"], c["total_ttc"]["valeur"]),
            "nb_lignes": (row["nb_lignes"], len(c["lignes"])),
        }
        for name, (got, want) in checks.items():
            scores[name].add(values_match(got, want))
    return scores


REPORT = ReportTexts(
    committed_label="Factures",
    committed_intro="Factures versées",
    pairing="Les lignes de facture sont appariées par leur code imprimé (`L01`…).",
    review_reasons=(
        "Les factures en revue le sont pour une variante d'écriture d'un fournisseur (désaccord "
        "avec la base de référence) ou un écart écrit dans la facture (somme des lignes, TVA, "
        "total TTC, taux inconnu, échéance) : tout écart est bloquant, un humain tranche."
    ),
    canonical="raison sociale de la référence, montants en euros tels qu'écrits, jamais recalculés",
    tolerance="Montants au centime près.",
    limits=(
        "Le mode mock connaît les deux mises en page du générateur : sa précision sur les PDF "
        "texte mesure surtout la chaîne (texte, routage, schéma, qualité), pas une IA.",
        LIMIT_MOCK_RETRIES,
        "Un écart écrit dans une facture (total faux, taux de TVA inconnu…) n'est jamais "
        "corrigé : le relecteur simulé ne tranche pas à la place d'un humain, la facture reste en "
        "revue. Un même numéro chez le même fournisseur avec un autre montant est refusé au "
        "versement (rapport en erreur).",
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
