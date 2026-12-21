"""Questions: rules of the mock translator, examples, dictionary and expert columns of the
roadworthiness tests (view ``v_controles_techniques``).

The detectors understand the document types, the written result, the validity (the engine's
generic detector: the view has ``est_valide`` and ``expire_dans_jours``), a brand or a centre
named in the question (known values of the dictionary), a registration plate, a mileage
threshold, a year, counts and groupings. Every answer is ordered (by test date by default),
so the engine's real estate default order is never used. Wiring the domain into the questions
API is phase 3 (P3-2).
"""

from __future__ import annotations

import re
from typing import Any

from sqlglot import exp

from diagbase.nlsql import moteur
from diagbase.nlsql.domaine import Analysis, QuestionSpec
from diagbase.nlsql.moteur import eq_or_in, key, ou, values_of

SUBJECT = "des contrôles techniques de véhicules"

DICTIONARY_COLUMNS: tuple[str, ...] = (
    "type_document",
    "resultat",
    "marque",
    "energie",
    "centre",
    "ville_centre",
)
DATE_COLUMNS: tuple[str, ...] = (
    "date_controle",
    "date_validite",
    "date_limite_contre_visite",
    "date_premiere_immatriculation",
)
DEFAULT_COLUMNS: tuple[str, ...] = (
    "controle_id",
    "type_document",
    "date_controle",
    "immatriculation",
    "marque",
    "modele",
    "kilometrage",
    "resultat",
    "nb_defaillances",
    "date_validite",
    "centre",
)
VARIANT_COLUMNS: tuple[str, ...] = ("marque", "centre", "ville_centre")

EXAMPLES: tuple[str, ...] = (
    "Combien de contrôles techniques sont enregistrés ?",
    "Quelles contre-visites ont été passées ?",
    "Quels contrôles sont défavorables ?",
    "Quels contrôles ont une défaillance critique ?",
    "Quels contrôles techniques expirent dans les 3 prochains mois ?",
    "Quels véhicules de plus de 150 000 km ?",
    "Combien de contrôles par centre ?",
    "Combien de contrôles par résultat ?",
)

TYPE_PATTERNS: list[tuple[str, str, str]] = [
    ("CT_CONTRE_VISITE", r"\bcontre.visites?\b", "contre-visites"),
    ("CT_PERIODIQUE", r"\bperiodiques?\b", "contrôles périodiques"),
]
RESULT_PATTERNS: list[tuple[list[str], str, str]] = [
    (["DEFAVORABLE_CRITIQUE"], r"\bcritiques?\b", "au résultat défavorable (défaillance critique)"),
    (["DEFAVORABLE_MAJEURE"], r"\bmajeures?\b", "au résultat défavorable (défaillance majeure)"),
    (
        ["DEFAVORABLE_MAJEURE", "DEFAVORABLE_CRITIQUE"],
        r"\bdefavorables?\b|\brecales?\b",
        "au résultat défavorable",
    ),
    (["FAVORABLE"], r"(?<!de)\bfavorables?\b", "au résultat favorable"),
]
GROUP_PATTERNS: list[tuple[str, str, str]] = [
    (r"par\s+centres?", "centre", "centre de contrôle"),
    (r"par\s+marques?", "marque", "marque"),
    (r"par\s+resultats?", "resultat", "résultat"),
    (r"par\s+(?:energies?|carburants?)", "energie", "énergie"),
    (r"par\s+types?", "type_document", "type de document"),
    (r"par\s+(?:villes?|communes?)", "ville_centre", "ville du centre"),
]
PLATE_RE = re.compile(r"\b([a-z]{2})-?(\d{3})-?([a-z]{2})\b")
KM_RE = re.compile(
    r"\b(?P<op>plus\s+de|au-dessus\s+de|moins\s+de|au-dessous\s+de)\s+"
    r"(?P<n>\d[\d\s]*?)\s*(?:km|kilometres?)\b"
)
YEAR_RE = re.compile(r"\b(?:de|en|depuis)\s+(?P<y>(?:19|20)\d{2})\b")


def detect_types(a: Analysis, dictionary: dict[str, Any]) -> None:
    for code, pattern, label in TYPE_PATTERNS:
        if re.search(pattern, a.folded):
            a.types.append(code)
            a.add(eq_or_in("type_document", [code]), label)
            return


DEFECT_RE = re.compile(r"\bdefaillances?\s+(?P<g>critiques?|majeures?)\b")


def detect_results(a: Analysis, dictionary: dict[str, Any]) -> None:
    """« une défaillance critique » reads the defects listed; « défavorable », « critique »
    alone read the written result (the two may differ: a gap is reported, never corrected)."""
    m = DEFECT_RE.search(a.folded)
    if m:
        critical = m.group("g").startswith("critique")
        column = "nb_defaillances_critiques" if critical else "nb_defaillances_majeures"
        label = "critique" if critical else "majeure"
        a.add(
            exp.GT(this=exp.column(column), expression=exp.Literal.number(0)),
            f"avec au moins une défaillance {label}",
        )
        return
    for codes, pattern, label in RESULT_PATTERNS:
        if re.search(pattern, a.folded):
            a.add(eq_or_in("resultat", codes), label)
            return


def _named(a: Analysis, dictionary: dict[str, Any], column: str) -> list[str]:
    space = f" {key(a.question)} "
    return [
        str(v)
        for v in sorted(values_of(dictionary, column), key=lambda v: -len(key(str(v))))
        if key(str(v)) and f" {key(str(v))} " in space
    ]


def detect_names(a: Analysis, dictionary: dict[str, Any]) -> None:
    for column, label in (("marque", "de marque"), ("centre", "passés au centre")):
        found = _named(a, dictionary, column)
        if found:
            a.add(eq_or_in(column, found), f"{label} {ou(found)}")


def detect_plate(a: Analysis, dictionary: dict[str, Any]) -> None:
    m = PLATE_RE.search(a.folded)
    if m:
        plate = "-".join(m.groups()).upper()
        a.add(exp.column("immatriculation").eq(exp.Literal.string(plate)), f"du véhicule {plate}")


def detect_mileage(a: Analysis, dictionary: dict[str, Any]) -> None:
    m = KM_RE.search(a.folded)
    if not m:
        return
    n = int(re.sub(r"\s", "", m.group("n")))
    col, value = exp.column("kilometrage"), exp.Literal.number(n)
    if m.group("op").startswith(("plus", "au-dessus")):
        a.add(exp.GT(this=col, expression=value), f"de plus de {n} km")
    else:
        a.add(exp.LT(this=col, expression=value), f"de moins de {n} km")


def detect_validity(a: Analysis, dictionary: dict[str, Any]) -> None:
    moteur.detect_validity(a)


def detect_years(a: Analysis, dictionary: dict[str, Any]) -> None:
    m = YEAR_RE.search(a.folded)
    if m:
        y = int(m.group("y"))
        a.add(
            exp.Between(
                this=exp.column("date_controle"),
                low=exp.Literal.string(f"{y}-01-01"),
                high=exp.Literal.string(f"{y}-12-31"),
            ),
            f"passés en {y}",
        )


def detect_shape(a: Analysis, dictionary: dict[str, Any]) -> None:
    a.count = bool(moteur.COUNT_RE.search(a.folded))
    for pattern, column, label in GROUP_PATTERNS:
        if re.search(r"\b" + pattern + r"\b", a.folded):
            a.group = (column, label)
            break
    if re.search(r"\b(?:le|la)\s+(?:dernier|derniere|plus\s+recente?)\b", a.folded):
        a.order.insert(0, ("date_controle", True))
        a.limit = 1
    # Always ordered: the engine's default order is a real estate column.
    a.order.append(("date_controle", True))


def columns_for(types: list[str]) -> list[str]:
    cols = list(DEFAULT_COLUMNS)
    if "CT_CONTRE_VISITE" in types:
        cols.insert(3, "controle_initial")
    return cols


QUESTIONS = QuestionSpec(
    subject=SUBJECT,
    examples=EXAMPLES,
    dictionary_columns=DICTIONARY_COLUMNS,
    date_columns=DATE_COLUMNS,
    expert_columns=DEFAULT_COLUMNS,
    detectors=(
        detect_types,
        detect_results,
        detect_names,
        detect_plate,
        detect_mileage,
        detect_validity,
        detect_years,
        detect_shape,
    ),
    columns_for=columns_for,
    variant_columns=VARIANT_COLUMNS,
)
