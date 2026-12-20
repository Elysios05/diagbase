"""Questions: rules of the mock translator, examples, dictionary and expert columns of the
supplier invoices (view ``v_factures``).

The detectors understand the document types, a supplier named in the question (known values
of the dictionary), the due dates, an amount threshold, a year, counts and groupings. Every
answer is ordered (by date of the invoice by default), so the engine's real estate default
order is never used. Wiring the domain into the questions API is phase 3 (P3-2).
"""

from __future__ import annotations

import re
from typing import Any

from sqlglot import exp

from diagbase.nlsql import moteur
from diagbase.nlsql.domaine import Analysis, QuestionSpec
from diagbase.nlsql.moteur import eq_or_in, key, ou, values_of

SUBJECT = "des factures et avoirs de fournisseurs"

DICTIONARY_COLUMNS: tuple[str, ...] = ("type_document", "fournisseur", "ville", "client", "devise")
DATE_COLUMNS: tuple[str, ...] = ("date_facture", "date_echeance")
DEFAULT_COLUMNS: tuple[str, ...] = (
    "facture_id",
    "type_document",
    "numero",
    "date_facture",
    "date_echeance",
    "fournisseur",
    "total_ht",
    "total_tva",
    "total_ttc",
)
VARIANT_COLUMNS: tuple[str, ...] = ("fournisseur", "ville", "client")

EXAMPLES: tuple[str, ...] = (
    "Combien de factures sont enregistrées ?",
    "Quels avoirs ont été reçus ?",
    "Quelles factures ont une échéance dépassée ?",
    "Quelles factures arrivent à échéance dans les 30 prochains jours ?",
    "Quelles factures de plus de 500 € ?",
    "Quel est le total TTC par fournisseur ?",
    "Combien de factures par fournisseur ?",
    "Quelles factures de 2026 ?",
)

TYPE_PATTERNS: list[tuple[str, str, str]] = [
    ("AVOIR", r"\bavoirs?\b", "avoirs"),
    ("FACTURE", r"\bfactures?\b(?!\s+d'origine)", "factures"),
]
GROUP_PATTERNS: list[tuple[str, str, str]] = [
    (r"par\s+fournisseurs?", "fournisseur", "fournisseur"),
    (r"par\s+types?", "type_document", "type de document"),
    (r"par\s+(?:villes?|communes?)", "ville", "ville"),
    (r"par\s+clients?", "client", "client"),
]
OVERDUE_RE = re.compile(
    r"\b(?:echeances?\s+(?:depassees?|passees?)|en\s+retard|impayees?|echues?)\b"
)
DUE_RE = re.compile(
    r"\becheances?\s+(?:dans|sous|d'ici)\s+(?:les\s+)?(?P<n>\d+)\s+(?:prochains\s+)?"
    r"(?P<unit>jours?|semaines?|mois)\b"
)
AMOUNT_RE = re.compile(
    r"\b(?P<op>plus\s+de|superieure?s?\s+a|au-dessus\s+de|moins\s+de|inferieure?s?\s+a)\s+"
    r"(?P<n>\d[\d\s]*?)\s*(?:€|euros?\b|eur\b)"
)
YEAR_RE = re.compile(r"\b(?:de|en|depuis)\s+(?P<y>(?:19|20)\d{2})\b")
TOTAL_RE = re.compile(r"\b(?:total|somme|montant\s+total)\b")


def detect_types(a: Analysis, dictionary: dict[str, Any]) -> None:
    labels = []
    for code, pattern, label in TYPE_PATTERNS:
        if re.search(pattern, a.folded):
            a.types.append(code)
            labels.append(label)
    # « factures » alone means every invoice document; only « avoirs » restricts.
    if a.types == ["AVOIR"]:
        a.add(eq_or_in("type_document", a.types), ou(labels))


def detect_suppliers(a: Analysis, dictionary: dict[str, Any]) -> None:
    space = f" {key(a.question)} "
    found = [
        str(v)
        for v in sorted(values_of(dictionary, "fournisseur"), key=lambda v: -len(key(str(v))))
        if key(str(v)) and f" {key(str(v))} " in space
    ]
    if found:
        a.add(eq_or_in("fournisseur", found), f"du fournisseur {ou(found)}")


def detect_due_dates(a: Analysis, dictionary: dict[str, Any]) -> None:
    m = DUE_RE.search(a.folded)
    if m:
        days = int(m.group("n")) * moteur.UNIT_DAYS.get(moteur.unit(m.group("unit")), 30)
        a.add(
            exp.Between(
                this=exp.column("echeance_dans_jours"),
                low=exp.Literal.number(0),
                high=exp.Literal.number(days),
            ),
            f"à échéance dans les {days} prochains jours",
        )
        a.order.append(("date_echeance", False))
    elif OVERDUE_RE.search(a.folded):
        a.add(exp.column("echeance_depassee").eq(exp.true()), "dont l'échéance est dépassée")
        a.order.append(("date_echeance", False))


def detect_amounts(a: Analysis, dictionary: dict[str, Any]) -> None:
    m = AMOUNT_RE.search(a.folded)
    if not m:
        return
    n = int(re.sub(r"\s", "", m.group("n")))
    col, value = exp.column("total_ttc"), exp.Literal.number(n)
    if m.group("op").startswith(("plus", "superieur", "au-dessus")):
        a.add(exp.GT(this=col, expression=value), f"de plus de {n} € TTC")
    else:
        a.add(exp.LT(this=col, expression=value), f"de moins de {n} € TTC")


def detect_years(a: Analysis, dictionary: dict[str, Any]) -> None:
    m = YEAR_RE.search(a.folded)
    if m:
        y = int(m.group("y"))
        a.add(
            exp.Between(
                this=exp.column("date_facture"),
                low=exp.Literal.string(f"{y}-01-01"),
                high=exp.Literal.string(f"{y}-12-31"),
            ),
            f"datées de {y}",
        )


def detect_shape(a: Analysis, dictionary: dict[str, Any]) -> None:
    a.count = bool(moteur.COUNT_RE.search(a.folded))
    for pattern, column, label in GROUP_PATTERNS:
        if re.search(r"\b" + pattern + r"\b", a.folded):
            a.group = (column, label)
            break
    if re.search(r"\b(?:la|le)\s+(?:derniere?|plus\s+recente?)\b", a.folded):
        a.order.insert(0, ("date_facture", True))
        a.limit = 1
    elif re.search(r"\b(?:plus\s+(?:grosses?|elevee?s?|importante?s?))\b", a.folded):
        a.order.insert(0, ("total_ttc", True))
    # Always ordered: the engine's default order is a real estate column.
    a.order.append(("date_facture", True))


def columns_for(types: list[str]) -> list[str]:
    cols = list(DEFAULT_COLUMNS)
    if "AVOIR" in types:
        cols.insert(3, "facture_origine")
    return cols


QUESTIONS = QuestionSpec(
    subject=SUBJECT,
    examples=EXAMPLES,
    dictionary_columns=DICTIONARY_COLUMNS,
    date_columns=DATE_COLUMNS,
    expert_columns=DEFAULT_COLUMNS,
    detectors=(
        detect_types,
        detect_suppliers,
        detect_due_dates,
        detect_amounts,
        detect_years,
        detect_shape,
    ),
    columns_for=columns_for,
    variant_columns=VARIANT_COLUMNS,
)
