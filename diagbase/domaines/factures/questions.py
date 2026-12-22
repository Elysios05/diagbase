"""Questions: rules of the mock translator, examples, dictionary and expert columns of the
supplier invoices (view ``v_factures``).

The detectors understand the document types, a supplier, a client or a city named in the
question (known values of the dictionary), a postcode, the due dates, an amount threshold, a
year, totals (sum of the amounts), counts and groupings. A list is ordered by date of the
invoice, newest first, unless the question asks otherwise.
"""

from __future__ import annotations

import re
from typing import Any

from sqlglot import exp

from diagbase.nlsql import moteur
from diagbase.nlsql.domaine import Analysis, QuestionSpec, Wording
from diagbase.nlsql.moteur import eq_or_in, ou

SUBJECT = "des factures et avoirs de fournisseurs"

WORDING = Wording(
    noun="factures",
    latest="factures les plus récentes",
    only_latest="la plus récente uniquement",
    hint=("Précisez par exemple un fournisseur, une échéance, un montant, une ville ou une année."),
)
DEFAULT_ORDER: tuple[tuple[str, bool], ...] = (("date_facture", True),)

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

# Example questions (suggestions); ``{ville}`` is filled with a real city of a supplier.
EXAMPLES: tuple[str, ...] = (
    "Combien de factures sont enregistrées ?",
    "Quels avoirs ont été reçus ?",
    "Quelles factures ont une échéance dépassée ?",
    "Quelles factures arrivent à échéance dans les 30 prochains jours ?",
    "Quelles factures de plus de 500 € ?",
    "Quelles factures de moins de 100 € ?",
    "Quel est le total TTC par fournisseur ?",
    "Quel est le montant total des avoirs ?",
    "Combien de factures par fournisseur ?",
    "Combien d'avoirs par fournisseur ?",
    "Combien de factures par ville ?",
    "Quelles factures de 2026 ?",
    "Quelles sont les plus grosses factures ?",
    "Quelle est la dernière facture reçue ?",
    "Quelles factures de fournisseurs à {ville} ?",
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
YEAR_RE = re.compile(r"\b(?P<op>de|en|depuis|avant|apres)\s+(?P<y>(?:19|20)\d{2})\b")
# « le total TTC », « le montant total », « la somme » (not « un total de plus de 500 € »).
TOTAL_RE = re.compile(
    r"\b(?:total|somme|montant\s+total|montant\s+cumule)\b"
    r"(?!\s+(?:\w+\s+)?(?:de\s+)?(?:plus|moins|superieur|inferieur|au-dessus))"
)


def detect_types(a: Analysis, dictionary: dict[str, Any]) -> None:
    labels = []
    for code, pattern, label in TYPE_PATTERNS:
        if re.search(pattern, a.folded):
            a.types.append(code)
            labels.append(label)
    # « factures » alone means every invoice document; only « avoirs » restricts.
    if a.types == ["AVOIR"]:
        a.add(eq_or_in("type_document", a.types), ou(labels))


def detect_names(a: Analysis, dictionary: dict[str, Any]) -> None:
    """A supplier or a client named in the question (known values only)."""
    for column, label in (("fournisseur", "du fournisseur"), ("client", "pour le client")):
        found = moteur.named_values(a, dictionary, column)
        if found:
            a.add(eq_or_in(column, found), f"{label} {ou(found)}")


def detect_place(a: Analysis, dictionary: dict[str, Any]) -> None:
    """City and postcode of the supplier."""
    names = moteur.named_values(a, dictionary, "fournisseur")
    names += moteur.named_values(a, dictionary, "client")
    moteur.detect_cities(a, dictionary, TYPE_PATTERNS, column="ville", ignore=names)
    moteur.detect_postcode(a, "code_postal")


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
        op = "en" if m.group("op") == "de" else m.group("op")
        word = {"en": "de", "apres": "d'après"}.get(op, op)
        a.add(moteur.year_condition(op, y, "date_facture"), f"datées {word} {y}")


def detect_total(a: Analysis, dictionary: dict[str, Any]) -> None:
    """« total TTC / HT / TVA », « montant total » → sum of the amounts."""
    if not TOTAL_RE.search(a.folded):
        return
    if re.search(r"\bht\b|hors\s+taxes?", a.folded):
        a.measure = ("SUM", "total_ht", "Total HT")
    elif re.search(r"\btva\b", a.folded):
        a.measure = ("SUM", "total_tva", "Total de TVA")
    else:
        a.measure = ("SUM", "total_ttc", "Total TTC")


def detect_shape(a: Analysis, dictionary: dict[str, Any]) -> None:
    moteur.detect_shape(a, GROUP_PATTERNS, date_column="date_facture")
    a.order_asked = bool(a.order)
    if re.search(r"\bplus\s+(?:grosses?|elevee?s?|importante?s?)\b", a.folded):
        a.order[:0] = [("total_ttc", True), ("date_facture", True)]
        a.phrases.append("de la plus grosse à la plus petite (TTC)")
        a.order_asked = True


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
        detect_names,
        detect_place,
        detect_due_dates,
        detect_amounts,
        detect_years,
        detect_total,
        detect_shape,
    ),
    columns_for=columns_for,
    variant_columns=VARIANT_COLUMNS,
    default_order=DEFAULT_ORDER,
    wording=WORDING,
    city_column="ville",
)
