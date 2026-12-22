"""Generic engine of the rule-based mock translator (docs/domaines.md §3.1, P1-7).

What does not depend on a domain: text helpers, numbers and durations, the detectors of
cities, places, validity, years and shape of the answer (count, group, order), and the
assembly of the SQL query and of its French reformulation. The domain gives its own rules
(type patterns, classes, results...) and the order of the detectors in a
:class:`~diagbase.nlsql.domaine.QuestionSpec`; :func:`translate_with` runs them.

No column or word of a domain is written here (P3-2): the generic detectors receive the
column they read (city, postcode, date...), and the words of the reformulation, the default
order and the hint of the « nothing understood » message come from ``QuestionSpec.wording``
and ``QuestionSpec.default_order``. The only columns named are the validity conventions
``expire_dans_jours`` and ``est_valide``, shared by every view that has a validity.

Leaf module: it imports nothing from the project but the contract
:mod:`diagbase.nlsql.domaine`, so a domain can import it without an import cycle.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from typing import Any

from sqlglot import exp

from diagbase.nlsql.domaine import Analysis, QuestionSpec

GENERAL_LIMIT = 50
LIKE_ESCAPE = "\\"

# (code, regex on the folded question, label) — e.g. the domain's document types.
Patterns = list[tuple[str, str, str]]


@dataclass(frozen=True)
class Traduction:
    sql: str
    reformulation: str
    source: str
    comprise: bool = True


# ======================================================================================
# Text helpers


def fold(text: str) -> str:
    """Lower-case and strip accents *character by character* (offsets are preserved)."""
    out = []
    for ch in text:
        if ch in "’`":
            out.append("'")
            continue
        base = unicodedata.normalize("NFD", ch)
        out.append((base[0] if base else ch).lower())
    return "".join(out)


def key(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", fold(text)).strip()


def like_escape(text: str) -> str:
    for ch in (LIKE_ESCAPE, "%", "_"):
        text = text.replace(ch, LIKE_ESCAPE + ch)
    return text


def ou(values: list[str]) -> str:
    if len(values) <= 1:
        return "".join(values)
    return ", ".join(values[:-1]) + " ou " + values[-1]


def eq_or_in(column: str, values: list[str]) -> exp.Expression:
    col = exp.column(column)
    if len(values) == 1:
        return col.eq(exp.Literal.string(values[0]))
    return col.isin(*[exp.Literal.string(v) for v in values])


def values_of(dictionary: dict[str, Any], column: str) -> list[Any]:
    valeurs = dictionary.get("valeurs", dictionary) if isinstance(dictionary, dict) else {}
    values = valeurs.get(column, []) if isinstance(valeurs, dict) else []
    return list(values) if isinstance(values, list | tuple) else []


# ======================================================================================
# Generic rules

NUM_WORDS = {
    "un": 1,
    "une": 1,
    "deux": 2,
    "trois": 3,
    "quatre": 4,
    "cinq": 5,
    "six": 6,
    "sept": 7,
    "huit": 8,
    "neuf": 9,
    "dix": 10,
    "onze": 11,
    "douze": 12,
    "quinze": 15,
    "vingt": 20,
    "trente": 30,
}
NUM = r"\d+|" + "|".join(NUM_WORDS)
UNIT_DAYS = {"jour": 1, "semaine": 7, "mois": 30, "an": 365, "annee": 365}

EXPIRY_RE = re.compile(
    r"(?:expir\w*|perim\w*|a\s+renouveler|fin\s+de\s+validite)\s+"
    r"(?:(?:d'ici|dans|sous|avant|en\s+moins\s+de|au\s+cours\s+des?)\s+)"
    r"(?:moins\s+de\s+)?"
    r"(?:(?:les|l'|la|le|un\s+delai\s+de)\s*)?"
    r"(?:(?P<n1>" + NUM + r")\s+)?(?:prochain(?:e)?s?\s+)?"
    r"(?P<unit>jours?|semaines?|mois|ans?|annees?)"
    r"(?:\s+prochain(?:e)?s?)?"
)
INVALID_RE = re.compile(
    r"\b(?:expires?|expirees?|perimes?|perimees?|plus\s+valides?|non\s+valides?"
    r"|invalides?|caduc|caducs|caduques?|hors\s+validite)\b"
)
VALID_RE = re.compile(
    r"\b(?:encore|toujours)\s+valides?\b|\bvalides?\b|\ben\s+cours\s+de\s+validite\b"
)

COUNT_RE = re.compile(r"\bcombien\b|\bnombre\s+(?:de|d')|\bcompter\b|\bdenombrer\b|\brepartition\b")
CP_RE = re.compile(r"(?<!\d)(\d{5})(?!\d)")
DEPT_RE = re.compile(r"\b(?:departement|dept\.?)\s+(?:du\s+|de\s+l'\s*|de\s+la\s+)?(\d{2}|2a|2b)\b")
LOT_RE = re.compile(r"\blot\s+(?:n\s*[°o]?\s*)?([a-z0-9]+)\b")
DATE_YEAR_RE = re.compile(r"\b(?P<op>en|depuis|avant|apres)\s+(?P<y>(?:19|20)\d{2})\b")
ADDRESS_RE = re.compile(
    r"(?P<num>\b\d+\s*(?:bis|ter)?\s*,?\s+)?"
    r"(?P<voie>\b(?:rue|avenue|av|boulevard|bd|allee|place|chemin|impasse|route|quai|cours"
    r"|square|passage|residence|lotissement)\b\.?)\s+"
    r"(?P<nom>[a-z0-9'%_\- ]+?)"
    r"(?=\s*(?:[?,.;!]|$)|\s+(?:a|au|aux|en|dans|qui|avec|ont|a-t-il|a-t-elle|est|sont|pour"
    r"|lot|de\s+la\s+ville|code)\b)"
)
UNKNOWN_CITY_RE = re.compile(
    r"(?:\b[àaÀ]|\bsur|\bvers)\s+((?:[A-ZÉÈÂÎ][\w'’-]+)(?:[ -][A-ZÉÈ][\w'’-]+)*)"
)


def number(token: str | None) -> int:
    if not token:
        return 1
    if token.isdigit():
        return int(token)
    return NUM_WORDS.get(token, 1)


def unit(token: str) -> str:
    for u in ("jour", "semaine", "mois", "annee"):
        if token.startswith(u):
            return u
    return "an"


def blank_out(a: Analysis, values: list[str]) -> str:
    """The question with every occurrence of ``values`` (accents and case ignored) blanked."""
    question = a.question
    for value in values:
        folded_value = fold(value)
        if not folded_value:
            continue
        for m in re.finditer(re.escape(folded_value), a.folded):
            question = question[: m.start()] + " " * len(value) + question[m.end() :]
    return question


def detect_cities(
    a: Analysis,
    dictionary: dict[str, Any],
    type_patterns: Patterns,
    *,
    column: str,
    ignore: list[str] | None = None,
) -> None:
    """Known cities of ``column`` (and its validated aliases); else a capitalised name after
    « à ».

    A capitalised name matching one of ``type_patterns`` (the domain's document types) or a
    lone class letter is not taken for a city. ``ignore``: names already understood (a
    landlord « Foncière de Brisemarre »), whose words are not read as a city.
    """
    question = blank_out(a, ignore) if ignore else a.question
    villes = [str(v) for v in values_of(dictionary, column)]
    space = f" {key(question)} "
    found: list[str] = []
    for ville in sorted(villes, key=lambda v: -len(key(v))):
        k = key(ville)
        if k and f" {k} " in space:
            found.append(ville)
            space = space.replace(f" {k} ", " ")
    # Aliases validated by an administrator (learned from user feedback).
    aliases = dictionary.get("alias", {}).get(column, {}) if isinstance(dictionary, dict) else {}
    for terme, valeur in aliases.items():
        if f" {terme} " in space and valeur not in found:
            found.append(valeur)
            space = space.replace(f" {terme} ", " ")
    if found:
        a.add(eq_or_in(column, found), f"à {ou(found)}")
        return
    # A capitalised name after "à" that is not a known city: filter anyway (honest empty
    # result) and say so.
    for m in UNKNOWN_CITY_RE.finditer(question):
        name = m.group(1).strip()
        if re.fullmatch(r"[A-G]", name) or any(
            re.search(pattern, fold(name)) for _, pattern, _ in type_patterns
        ):
            continue
        a.add(eq_or_in(column, [name]), f"à {name}")
        a.notes.append(f"aucune ville « {name} » n'est connue dans la base")
        return


def named_values(a: Analysis, dictionary: dict[str, Any], column: str) -> list[str]:
    """Known values of ``column`` written as whole words in the question, longest first."""
    space = f" {key(a.question)} "
    return [
        str(v)
        for v in sorted(values_of(dictionary, column), key=lambda v: -len(key(str(v))))
        if key(str(v)) and f" {key(str(v))} " in space
    ]


def detect_named(a: Analysis, dictionary: dict[str, Any], column: str, label: str) -> None:
    """Filter on the known values of ``column`` named in the question (``label`` + values),
    in dictionary order."""
    space = f" {key(a.question)} "
    noms = [str(n) for n in values_of(dictionary, column) if f" {key(str(n))} " in space]
    if noms:
        a.add(eq_or_in(column, noms), f"{label} {ou(noms)}")


def detect_postcode(a: Analysis, column: str) -> None:
    """A five-digit postcode, else « département 35 » (prefix of the postcode)."""
    cps = list(dict.fromkeys(CP_RE.findall(a.folded)))
    if cps:
        a.add(eq_or_in(column, cps), f"code postal {ou(cps)}")
        return
    m = DEPT_RE.search(a.folded)
    if m:
        dept = m.group(1).upper()
        a.add(
            exp.column(column).like(exp.Literal.string(f"{dept}%")),
            f"dans le département {dept}",
        )


def detect_patterns(a: Analysis, patterns: Patterns, column: str, label: str) -> None:
    """Every ``(code, regex, label)`` of ``patterns`` found → ``column IN (codes)``."""
    codes = []
    labels = []
    for code, pattern, text in patterns:
        if re.search(pattern, a.folded):
            codes.append(code)
            labels.append(text)
    if codes:
        a.add(eq_or_in(column, codes), f"{label} {ou(labels)}")


def detect_lot(a: Analysis, column: str) -> None:
    lot = LOT_RE.search(a.folded)
    if lot:
        value = a.question[lot.start(1) : lot.end(1)]
        a.add(eq_or_in(column, [value]), f"lot {value}")


def detect_address(a: Analysis, column: str) -> None:
    """A partial street address (« 12 rue des Lilas ») → ``LOWER(column) LIKE``."""
    addr = ADDRESS_RE.search(a.folded)
    if addr:
        original = a.question.lower()
        pieces = []
        if addr.group("num"):
            pieces.append(re.sub(r"[\s,]+", "", original[addr.start("num") : addr.end("num")]))
        voie = original[addr.start("voie") : addr.end("nom")]
        pieces.append(re.sub(r"\s+", " ", voie).strip())
        pattern = "%" + "%".join(like_escape(p) for p in pieces) + "%"
        cond = exp.Escape(
            this=exp.Like(
                this=exp.Lower(this=exp.column(column)), expression=exp.Literal.string(pattern)
            ),
            expression=exp.Literal.string(LIKE_ESCAPE),
        )
        a.add(cond, f"dont l'adresse contient « {' '.join(pieces)} »")


def detect_validity(a: Analysis) -> None:
    """Expiry window and validity, on the view conventions ``expire_dans_jours`` and
    ``est_valide`` (the same in every view that has a validity)."""
    m = EXPIRY_RE.search(a.folded)
    if m:
        n = number(m.group("n1"))
        u = unit(m.group("unit"))
        days = n * UNIT_DAYS.get(u, 30)
        unit_label = {"jour": "jour", "semaine": "semaine", "mois": "mois"}.get(u, "an")
        plural = "s" if n > 1 and unit_label != "mois" else ""
        a.add(
            exp.Between(
                this=exp.column("expire_dans_jours"),
                low=exp.Literal.number(0),
                high=exp.Literal.number(days),
            ),
            f"qui expirent dans les {days} prochains jours ({n} {unit_label}{plural})",
        )
        a.order.append(("expire_dans_jours", False))
        return
    if INVALID_RE.search(a.folded):
        a.add(exp.column("est_valide").eq(exp.false()), "expirés (plus valides)")
        a.order.append(("expire_dans_jours", True))
    elif VALID_RE.search(a.folded):
        a.add(exp.column("est_valide").eq(exp.true()), "encore valides")


def year_condition(op: str, year: int, column: str) -> exp.Expression:
    """``op`` (en / depuis / avant / après) ``year`` on a date ``column``."""
    col = exp.column(column)
    if op == "en":
        return exp.Between(
            this=col,
            low=exp.Literal.string(f"{year}-01-01"),
            high=exp.Literal.string(f"{year}-12-31"),
        )
    if op == "depuis":
        return exp.GTE(this=col, expression=exp.Literal.string(f"{year}-01-01"))
    if op == "avant":
        return exp.LT(this=col, expression=exp.Literal.string(f"{year}-01-01"))
    return exp.GT(this=col, expression=exp.Literal.string(f"{year}-12-31"))


def detect_date_year(
    a: Analysis, column: str, participle: str, skip: list[tuple[int, int]] | None = None
) -> None:
    """« en 2024 », « depuis 2022 », « avant / après 2020 » on the date ``column``, the label
    starting with ``participle`` (« passés », « datées »). Matches inside the ``skip`` spans
    of the folded question (already used by another detector) are ignored."""
    for m in DATE_YEAR_RE.finditer(a.folded):
        if any(s <= m.start() < e for s, e in skip or []):
            continue
        y = int(m.group("y"))
        op = m.group("op")
        word = "après" if op == "apres" else op
        a.add(year_condition(op, y, column), f"{participle} {word} {y}")
        break


LATEST_RE = r"\b(?:le|la)\s+(?:dernier|derniere|plus\s+recente?)\b"
OLDEST_RE = r"\bplus\s+ancien(?:ne)?s?\b"


def detect_shape(
    a: Analysis, group_patterns: Patterns, *, date_column: str, oldest: str = OLDEST_RE
) -> None:
    """Count, group by (``group_patterns``: regex, column, label) and order on the domain's
    main ``date_column`` (« le dernier » = newest only, ``oldest`` = oldest first)."""
    a.count = bool(COUNT_RE.search(a.folded))
    for pattern, column, label in group_patterns:
        if re.search(r"\b" + pattern + r"\b", a.folded):
            a.group = (column, label)
            break
    if re.search(LATEST_RE, a.folded):
        a.order.insert(0, (date_column, True))
        a.limit = 1
    elif re.search(oldest, a.folded):
        a.order.insert(0, (date_column, False))


# ======================================================================================
# Assembly


def translate_with(
    question: str,
    dictionary: dict[str, Any],
    dialect: str,
    spec: QuestionSpec,
    view_name: str,
) -> Traduction:
    """Deterministic rule-based translation (no network) with the rules of ``spec``."""
    a = Analysis(question=question.strip(), folded=fold(question.strip()))
    w = spec.wording
    for detector in spec.detectors:
        detector(a, dictionary)

    where = exp.and_(*a.conditions) if a.conditions else None
    understood = bool(a.conditions or a.group or a.count or a.measure or a.order_asked)
    query: exp.Select
    if a.measure:
        function, measured, label = a.measure
        agg: exp.Expression = (
            exp.Avg(this=exp.column(measured))
            if function == "AVG"
            else exp.Sum(this=exp.column(measured))
        )
        name = "moyenne" if function == "AVG" else "total"
        if a.group:
            column, group_label = a.group
            query = exp.select(exp.column(column), exp.alias_(agg, name)).from_(view_name)
            if where is not None:
                query = query.where(where)
            query = query.group_by(exp.column(column)).order_by(
                exp.Ordered(this=exp.column(name), desc=True),
                exp.Ordered(this=exp.column(column), desc=False),
            )
            head = f"{label} par {group_label}"
        else:
            query = exp.select(exp.alias_(agg, name)).from_(view_name)
            if where is not None:
                query = query.where(where)
            head = label
    elif a.group:
        column, label = a.group
        query = exp.select(
            exp.column(column), exp.alias_(exp.Count(this=exp.Star()), "nombre")
        ).from_(view_name)
        if where is not None:
            query = query.where(where)
        query = query.group_by(exp.column(column)).order_by(
            exp.Ordered(this=exp.column("nombre"), desc=True),
            exp.Ordered(this=exp.column(column), desc=False),
        )
        head = f"Nombre de {w.noun} par {label}"
    elif a.count:
        query = exp.select(exp.alias_(exp.Count(this=exp.Star()), "nombre")).from_(view_name)
        if where is not None:
            query = query.where(where)
        head = f"Nombre de {w.noun}"
    else:
        query = exp.select(*[exp.column(c) for c in spec.columns_for(a.types)]).from_(view_name)
        if where is not None:
            query = query.where(where)
        order = a.order or list(spec.default_order)
        seen: set[str] = set()
        for col, desc in order:
            if col not in seen:
                seen.add(col)
                query = query.order_by(exp.Ordered(this=exp.column(col), desc=desc), copy=False)
        if not understood:
            query = query.limit(GENERAL_LIMIT)
        elif a.limit:
            query = query.limit(a.limit)
        head = w.noun[:1].upper() + w.noun[1:]

    if not understood:
        reformulation = (
            "Je n'ai reconnu aucun critère précis dans votre question : voici, à titre "
            f"indicatif, les {GENERAL_LIMIT} {w.latest} (requête générale bornée). {w.hint}"
        )
    else:
        reformulation = f"J'ai compris : {head}"
        if a.phrases:
            reformulation += " — " + ", ".join(a.phrases)
        if a.limit == 1 and not (a.group or a.count or a.measure):
            reformulation += f" ({w.only_latest})"
        reformulation += "."
        if a.notes:
            reformulation += " Attention : " + " ; ".join(a.notes) + "."
    return Traduction(
        sql=query.sql(dialect=dialect),
        reformulation=reformulation,
        source="mock",
        comprise=understood,
    )
