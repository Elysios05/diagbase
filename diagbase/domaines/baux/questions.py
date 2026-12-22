"""Questions: rules of the mock translator, examples, dictionary and expert columns of the
residential leases (view ``v_baux``).

The detectors understand the lease types, a landlord or a city named in the question (known
values of the dictionary), a postcode, a partial address, a lot, leases ending soon or already
ended, a rent threshold (per month or per m²), the way charges are paid, a year of effect, the
average rent, counts and groupings. A list is ordered by effective date, newest first, unless
the question asks otherwise.
"""

from __future__ import annotations

import re
from typing import Any

from sqlglot import exp

from diagbase.nlsql import moteur
from diagbase.nlsql.domaine import Analysis, QuestionSpec, Wording
from diagbase.nlsql.moteur import eq_or_in, ou

SUBJECT = "des baux d'habitation (contrats de location)"

WORDING = Wording(
    noun="baux",
    latest="baux les plus récents",
    only_latest="le plus récent uniquement",
    hint=(
        "Précisez par exemple un type de bail (vide ou meublé), une ville, un bailleur, un "
        "loyer ou une fin de bail."
    ),
)
DEFAULT_ORDER: tuple[tuple[str, bool], ...] = (("date_effet", True),)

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

# Example questions (suggestions); ``{ville}`` is filled with a real city of a lease.
EXAMPLES: tuple[str, ...] = (
    "Combien de baux sont enregistrés ?",
    "Quels baux meublés ?",
    "Quels baux vides ?",
    "Quels baux se terminent dans les 6 prochains mois ?",
    "Quels baux sont terminés ?",
    "Quels baux ont un loyer de plus de 800 € ?",
    "Quels baux ont un loyer au m² de plus de 15 € ?",
    "Quels baux ont des charges au forfait ?",
    "Quel est le loyer moyen par ville ?",
    "Combien de baux par ville ?",
    "Combien de baux par bailleur ?",
    "Quels baux ont pris effet en 2026 ?",
    "Quels sont les baux les plus chers ?",
    "Quel est le bail le plus récent ?",
    "Quels baux à {ville} ?",
)

TYPE_PATTERNS: list[tuple[str, str, str]] = [
    ("BAIL_MEUBLE", r"\bmeubles?\b|\bmeublees?\b", "meublés"),
    ("BAIL_VIDE", r"\bvides?\b|\bnon\s+meubles?\b|\bnus\b", "vides"),
]
GROUP_PATTERNS: list[tuple[str, str, str]] = [
    (r"par\s+bailleurs?", "bailleur", "bailleur"),
    (r"par\s+types?\s+de\s+logements?", "type_logement", "type de logement"),
    (r"par\s+types?", "type_document", "type de bail"),
    (r"par\s+(?:villes?|communes?)", "ville", "ville"),
]
ENDING_RE = re.compile(
    r"\b(?:se\s+terminent|terminent|finissent|expirent|arrivent\s+a\s+(?:terme|echeance)"
    r"|prennent\s+fin)\s+(?:dans|sous|d'ici)\s+(?:les\s+)?(?P<n>\d+)\s+(?:prochains?\s+)?"
    r"(?P<unit>jours?|semaines?|mois|ans?)\b"
)
ENDED_RE = re.compile(r"\b(?:termines?|terminees?|expires?|echus?|arrives?\s+a\s+terme)\b")
OP = r"(?P<op>plus\s+de|superieure?s?\s+a|au-dessus\s+de|moins\s+de|inferieure?s?\s+a)"
AMOUNT = r"(?P<n>\d[\d\s]*?)\s*(?:€|euros?\b|eur\b)"
PER_M2 = r"(?:au|par)\s+(?:m2|m²|metre\s+carre)"
RENT_M2_RE = re.compile(
    r"\bloyers?\s+(?:hors\s+charges\s+)?" + PER_M2 + r"\s+(?:de\s+)?" + OP + r"\s+" + AMOUNT
)
RENT_RE = re.compile(r"\bloyers?\s+(?:hors\s+charges\s+)?(?:de\s+)?" + OP + r"\s+" + AMOUNT)
YEAR_RE = re.compile(r"\b(?:effet\s+)?(?P<op>en|de|depuis|avant|apres)\s+(?P<y>(?:19|20)\d{2})\b")
MEAN_RE = re.compile(r"\bmoyens?\b|\bmoyennes?\b")
CHARGES_RE = re.compile(r"\b(?:au\s+)?forfait\b|\bforfaitaires?\b|\bprovisions?\b")


def detect_types(a: Analysis, dictionary: dict[str, Any]) -> None:
    folded = re.sub(r"\bnon\s+meubles?\b", "vide", a.folded)
    labels = []
    for code, pattern, label in TYPE_PATTERNS:
        if re.search(pattern, folded):
            a.types.append(code)
            labels.append(label)
    if len(a.types) == 1:
        a.add(eq_or_in("type_document", a.types), ou(labels))


def detect_landlords(a: Analysis, dictionary: dict[str, Any]) -> None:
    found = moteur.named_values(a, dictionary, "bailleur")
    if found:
        a.add(eq_or_in("bailleur", found), f"du bailleur {ou(found)}")


def detect_place(a: Analysis, dictionary: dict[str, Any]) -> None:
    """City, postcode or department, lot and partial address of the dwelling."""
    landlords = moteur.named_values(a, dictionary, "bailleur")
    moteur.detect_cities(a, dictionary, TYPE_PATTERNS, column="ville", ignore=landlords)
    moteur.detect_postcode(a, "code_postal")
    moteur.detect_lot(a, "lot")
    moteur.detect_address(a, "adresse")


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
    """A threshold on the rent per m² (« loyer au m² de plus de 15 € ») or per month."""
    m = RENT_M2_RE.search(a.folded)
    column, unit = "loyer_m2", "€ par m²"
    if not m:
        m = RENT_RE.search(a.folded)
        column, unit = "loyer_hc", "€ par mois"
    if not m:
        return
    n = int(re.sub(r"\s", "", m.group("n")))
    col, value = exp.column(column), exp.Literal.number(n)
    if m.group("op").startswith(("plus", "superieur", "au-dessus")):
        a.add(exp.GT(this=col, expression=value), f"au loyer de plus de {n} {unit}")
    else:
        a.add(exp.LT(this=col, expression=value), f"au loyer de moins de {n} {unit}")


def detect_charges(a: Analysis, dictionary: dict[str, Any]) -> None:
    m = CHARGES_RE.search(a.folded)
    if m:
        forfait = "forfait" in m.group(0)
        value = "FORFAIT" if forfait else "PROVISION"
        label = "aux charges forfaitaires" if forfait else "aux charges par provision"
        a.add(exp.column("modalite_charges").eq(exp.Literal.string(value)), label)


def detect_years(a: Analysis, dictionary: dict[str, Any]) -> None:
    m = YEAR_RE.search(a.folded)
    if m:
        y = int(m.group("y"))
        op = "en" if m.group("op") == "de" else m.group("op")
        word = "après" if op == "apres" else op
        a.add(moteur.year_condition(op, y, "date_effet"), f"ayant pris effet {word} {y}")


def detect_mean(a: Analysis, dictionary: dict[str, Any]) -> None:
    """« loyer moyen » (per month, or per m²) → mean of the rent."""
    if MEAN_RE.search(a.folded) and re.search(r"\bloyers?\b", a.folded):
        if re.search(PER_M2, a.folded):
            a.measure = ("AVG", "loyer_m2", "Loyer moyen au m²")
        else:
            a.measure = ("AVG", "loyer_hc", "Loyer moyen hors charges")


def detect_shape(a: Analysis, dictionary: dict[str, Any]) -> None:
    moteur.detect_shape(a, GROUP_PATTERNS, date_column="date_effet")
    a.order_asked = bool(a.order)
    if re.search(r"\bplus\s+(?:chers?|eleves?)\b", a.folded):
        a.order[:0] = [("loyer_hc", True), ("date_effet", True)]
        a.phrases.append("du loyer le plus élevé au plus bas")
        a.order_asked = True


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
        detect_place,
        detect_end,
        detect_rent,
        detect_charges,
        detect_years,
        detect_mean,
        detect_shape,
    ),
    columns_for=columns_for,
    variant_columns=VARIANT_COLUMNS,
    default_order=DEFAULT_ORDER,
    wording=WORDING,
    city_column="ville",
)
