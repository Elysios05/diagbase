"""Questions: rules of the mock translator, examples, dictionary and expert columns of the
residential leases (view ``v_baux``).

The detectors understand the lease types, a city or a landlord named in the question (known
values of the dictionary), leases ending soon or already ended, a rent threshold, a year of
effect, counts and groupings. Every answer is ordered (by effective date by default), so the
engine's real estate default order is never used. Wiring the domain into the questions API is
phase 3 (P3-2).
"""

from __future__ import annotations

import re
from typing import Any

from sqlglot import exp

from diagbase.nlsql import moteur
from diagbase.nlsql.domaine import Analysis, QuestionSpec
from diagbase.nlsql.moteur import eq_or_in, key, ou, values_of

SUBJECT = "des baux d'habitation (contrats de location)"

DICTIONARY_COLUMNS: tuple[str, ...] = (
    "type_document",
    "bailleur",
    "ville",
    "type_logement",
    "modalite_charges",
)
DATE_COLUMNS: tuple[str, ...] = ("date_signature", "date_effet", "date_fin")
DEFAULT_COLUMNS: tuple[str, ...] = (
    "bail_id",
    "type_document",
    "bailleur",
    "locataires",
    "adresse",
    "ville",
    "date_effet",
    "date_fin",
    "loyer_hc",
    "charges",
    "depot_garantie",
)
VARIANT_COLUMNS: tuple[str, ...] = ("bailleur", "ville")

EXAMPLES: tuple[str, ...] = (
    "Combien de baux sont enregistrés ?",
    "Quels baux meublés ?",
    "Quels baux se terminent dans les 6 prochains mois ?",
    "Quels baux sont terminés ?",
    "Quels baux ont un loyer de plus de 800 € ?",
    "Combien de baux par ville ?",
    "Combien de baux par bailleur ?",
    "Quels baux ont pris effet en 2026 ?",
)

TYPE_PATTERNS: list[tuple[str, str, str]] = [
    ("BAIL_MEUBLE", r"\bmeubles?\b|\bmeublees?\b", "meublés"),
    ("BAIL_VIDE", r"\bvides?\b|\bnon\s+meubles?\b|\bnus\b", "vides"),
]
GROUP_PATTERNS: list[tuple[str, str, str]] = [
    (r"par\s+bailleurs?", "bailleur", "bailleur"),
    (r"par\s+types?", "type_document", "type de bail"),
    (r"par\s+(?:villes?|communes?)", "ville", "ville"),
]
ENDING_RE = re.compile(
    r"\b(?:se\s+terminent|terminent|finissent|expirent|arrivent\s+a\s+(?:terme|echeance)"
    r"|prennent\s+fin)\s+(?:dans|sous|d'ici)\s+(?:les\s+)?(?P<n>\d+)\s+(?:prochains?\s+)?"
    r"(?P<unit>jours?|semaines?|mois|ans?)\b"
)
ENDED_RE = re.compile(r"\b(?:termines?|terminees?|expires?|echus?|arrives?\s+a\s+terme)\b")
RENT_RE = re.compile(
    r"\bloyers?\s+(?:hors\s+charges\s+)?(?:de\s+)?(?P<op>plus\s+de|superieure?s?\s+a|"
    r"au-dessus\s+de|moins\s+de|inferieure?s?\s+a)\s+(?P<n>\d[\d\s]*?)\s*(?:€|euros?\b|eur\b)"
)
YEAR_RE = re.compile(r"\b(?:effet\s+)?(?:en|de|depuis)\s+(?P<y>(?:19|20)\d{2})\b")


def detect_types(a: Analysis, dictionary: dict[str, Any]) -> None:
    folded = re.sub(r"\bnon\s+meubles?\b", "vide", a.folded)
    labels = []
    for code, pattern, label in TYPE_PATTERNS:
        if re.search(pattern, folded):
            a.types.append(code)
            labels.append(label)
    if len(a.types) == 1:
        a.add(eq_or_in("type_document", a.types), f"baux {ou(labels)}")


def _named(a: Analysis, dictionary: dict[str, Any], column: str) -> list[str]:
    space = f" {key(a.question)} "
    return [
        str(v)
        for v in sorted(values_of(dictionary, column), key=lambda v: -len(key(str(v))))
        if key(str(v)) and f" {key(str(v))} " in space
    ]


def detect_landlords(a: Analysis, dictionary: dict[str, Any]) -> None:
    found = _named(a, dictionary, "bailleur")
    if found:
        a.add(eq_or_in("bailleur", found), f"du bailleur {ou(found)}")


def detect_cities(a: Analysis, dictionary: dict[str, Any]) -> None:
    found = _named(a, dictionary, "ville")
    if found:
        a.add(eq_or_in("ville", found), f"à {ou(found)}")


def detect_end(a: Analysis, dictionary: dict[str, Any]) -> None:
    m = ENDING_RE.search(a.folded)
    if m:
        days = int(m.group("n")) * moteur.UNIT_DAYS.get(moteur.unit(m.group("unit")), 30)
        a.add(
            exp.Between(
                this=exp.column("expire_dans_jours"),
                low=exp.Literal.number(0),
                high=exp.Literal.number(days),
            ),
            f"qui se terminent dans les {days} prochains jours",
        )
        a.order.append(("date_fin", False))
    elif ENDED_RE.search(a.folded):
        a.add(
            exp.LT(this=exp.column("expire_dans_jours"), expression=exp.Literal.number(0)),
            "terminés",
        )
        a.order.append(("date_fin", True))


def detect_rent(a: Analysis, dictionary: dict[str, Any]) -> None:
    m = RENT_RE.search(a.folded)
    if not m:
        return
    n = int(re.sub(r"\s", "", m.group("n")))
    col, value = exp.column("loyer_hc"), exp.Literal.number(n)
    if m.group("op").startswith(("plus", "superieur", "au-dessus")):
        a.add(exp.GT(this=col, expression=value), f"au loyer de plus de {n} € par mois")
    else:
        a.add(exp.LT(this=col, expression=value), f"au loyer de moins de {n} € par mois")


def detect_years(a: Analysis, dictionary: dict[str, Any]) -> None:
    m = YEAR_RE.search(a.folded)
    if m:
        y = int(m.group("y"))
        a.add(
            exp.Between(
                this=exp.column("date_effet"),
                low=exp.Literal.string(f"{y}-01-01"),
                high=exp.Literal.string(f"{y}-12-31"),
            ),
            f"ayant pris effet en {y}",
        )


def detect_shape(a: Analysis, dictionary: dict[str, Any]) -> None:
    a.count = bool(moteur.COUNT_RE.search(a.folded))
    for pattern, column, label in GROUP_PATTERNS:
        if re.search(r"\b" + pattern + r"\b", a.folded):
            a.group = (column, label)
            break
    if re.search(r"\b(?:le|la)\s+(?:dernier|plus\s+recent)\b", a.folded):
        a.order.insert(0, ("date_effet", True))
        a.limit = 1
    elif re.search(r"\b(?:plus\s+(?:chers?|eleves?))\b", a.folded):
        a.order.insert(0, ("loyer_hc", True))
    # Always ordered: the engine's default order is a real estate column.
    a.order.append(("date_effet", True))


def columns_for(types: list[str]) -> list[str]:
    cols = list(DEFAULT_COLUMNS)
    if "BAIL_VIDE" in types or "BAIL_MEUBLE" in types:
        cols.insert(cols.index("charges") + 1, "modalite_charges")
    return cols


QUESTIONS = QuestionSpec(
    subject=SUBJECT,
    examples=EXAMPLES,
    dictionary_columns=DICTIONARY_COLUMNS,
    date_columns=DATE_COLUMNS,
    expert_columns=DEFAULT_COLUMNS,
    detectors=(
        detect_types,
        detect_landlords,
        detect_cities,
        detect_end,
        detect_rent,
        detect_years,
        detect_shape,
    ),
    columns_for=columns_for,
    variant_columns=VARIANT_COLUMNS,
)
