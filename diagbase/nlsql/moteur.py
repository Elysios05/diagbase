"""Generic engine of the rule-based mock translator (docs/domaines.md §3.1, P1-7).

What does not depend on a domain: text helpers, numbers and durations, the detectors of
cities, places, validity, years and shape of the answer (count, group, order), and the
assembly of the SQL query and of its French reformulation. The domain gives its own rules
(type patterns, classes, results...) and the order of the detectors in a
:class:`~diagbase.nlsql.domaine.QuestionSpec`; :func:`translate_with` runs them.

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
CONSTRUCTION_RE = re.compile(
    r"\b(?:construit\w*|construction|bati\w*|edifie\w*)\s+(?P<op>avant|apres|en|depuis)\s+"
    r"(?:l'annee\s+)?(?P<y>\d{4})\b"
)
VISIT_YEAR_RE = re.compile(r"\b(?P<op>en|depuis|avant|apres)\s+(?P<y>(?:19|20)\d{2})\b")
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


def detect_cities(a: Analysis, dictionary: dict[str, Any], type_patterns: Patterns) -> None:
    """Known cities (and validated aliases); else a capitalised name after « à ».

    A capitalised name matching one of ``type_patterns`` (the domain's document types) or a
    lone class letter is not taken for a city.
    """
    villes = [str(v) for v in values_of(dictionary, "ville")]
    space = f" {key(a.question)} "
    found: list[str] = []
    for ville in sorted(villes, key=lambda v: -len(key(v))):
        k = key(ville)
        if k and f" {k} " in space:
            found.append(ville)
            space = space.replace(f" {k} ", " ")
    # Aliases validated by an administrator (learned from user feedback).
    aliases = dictionary.get("alias", {}).get("ville", {}) if isinstance(dictionary, dict) else {}
    for terme, valeur in aliases.items():
        if f" {terme} " in space and valeur not in found:
            found.append(valeur)
            space = space.replace(f" {terme} ", " ")
    if found:
        a.add(eq_or_in("ville", found), f"à {ou(found)}")
        return
    # A capitalised name after "à" that is not a known city: filter anyway (honest empty
    # result) and say so.
    for m in UNKNOWN_CITY_RE.finditer(a.question):
        name = m.group(1).strip()
        if re.fullmatch(r"[A-G]", name) or any(
            re.search(pattern, fold(name)) for _, pattern, _ in type_patterns
        ):
            continue
        a.add(eq_or_in("ville", [name]), f"à {name}")
        a.notes.append(f"aucune ville « {name} » n'est connue dans la base")
        return


def detect_place(a: Analysis, dictionary: dict[str, Any], property_patterns: Patterns) -> None:
    """Postcode or department, kind of property (``property_patterns``), diagnostician, lot
    and partial address."""
    cps = list(dict.fromkeys(CP_RE.findall(a.folded)))
    if cps:
        a.add(eq_or_in("code_postal", cps), f"code postal {ou(cps)}")
    else:
        m = DEPT_RE.search(a.folded)
        if m:
            dept = m.group(1).upper()
            a.add(
                exp.column("code_postal").like(exp.Literal.string(f"{dept}%")),
                f"dans le département {dept}",
            )
    labels = []
    biens = []
    for code, pattern, label in property_patterns:
        if re.search(pattern, a.folded):
            biens.append(code)
            labels.append(label)
    if biens:
        a.add(eq_or_in("type_bien", biens), f"pour des {ou(labels)}")
    space = f" {key(a.question)} "
    noms = [str(n) for n in values_of(dictionary, "diagnostiqueur") if f" {key(str(n))} " in space]
    if noms:
        a.add(eq_or_in("diagnostiqueur", noms), f"réalisés par {ou(noms)}")
    lot = LOT_RE.search(a.folded)
    if lot:
        value = a.question[lot.start(1) : lot.end(1)]
        a.add(eq_or_in("lot", [value]), f"lot {value}")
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
                this=exp.Lower(this=exp.column("adresse")), expression=exp.Literal.string(pattern)
            ),
            expression=exp.Literal.string(LIKE_ESCAPE),
        )
        a.add(cond, f"dont l'adresse contient « {' '.join(pieces)} »")


def detect_validity(a: Analysis) -> None:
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


def detect_years(a: Analysis) -> None:
    used: list[tuple[int, int]] = []
    m = CONSTRUCTION_RE.search(a.folded)
    if m:
        used.append(m.span())
        y = int(m.group("y"))
        col = exp.column("annee_construction")
        op = m.group("op")
        cond: exp.Expression
        if op == "avant":
            cond, label = (
                exp.LT(this=col, expression=exp.Literal.number(y)),
                f"construits avant {y}",
            )
        elif op == "apres":
            cond, label = (
                exp.GT(this=col, expression=exp.Literal.number(y)),
                f"construits après {y}",
            )
        elif op == "depuis":
            cond, label = (
                exp.GTE(this=col, expression=exp.Literal.number(y)),
                f"construits depuis {y}",
            )
        else:
            cond, label = col.eq(exp.Literal.number(y)), f"construits en {y}"
        a.add(cond, label)
    for m in VISIT_YEAR_RE.finditer(a.folded):
        if any(s <= m.start() < e for s, e in used):
            continue
        y = int(m.group("y"))
        col = exp.column("date_visite")
        op = m.group("op")
        if op == "en":
            cond = exp.Between(
                this=col,
                low=exp.Literal.string(f"{y}-01-01"),
                high=exp.Literal.string(f"{y}-12-31"),
            )
            label = f"visités en {y}"
        elif op == "depuis":
            cond, label = (
                exp.GTE(this=col, expression=exp.Literal.string(f"{y}-01-01")),
                f"visités depuis {y}",
            )
        elif op == "avant":
            cond, label = (
                exp.LT(this=col, expression=exp.Literal.string(f"{y}-01-01")),
                f"visités avant {y}",
            )
        else:
            cond, label = (
                exp.GT(this=col, expression=exp.Literal.string(f"{y}-12-31")),
                f"visités après {y}",
            )
        a.add(cond, label)
        break


def detect_shape(a: Analysis, group_patterns: Patterns) -> None:
    """Count, group by (``group_patterns``: regex, column, label) and order."""
    a.count = bool(COUNT_RE.search(a.folded))
    for pattern, column, label in group_patterns:
        if re.search(r"\b" + pattern + r"\b", a.folded):
            a.group = (column, label)
            break
    if re.search(r"\b(?:le|la)\s+(?:dernier|derniere|plus\s+recente?)\b", a.folded):
        a.order.insert(0, ("date_visite", True))
        a.limit = 1
    elif re.search(r"\bplus\s+ancien(?:ne)?s?\b|\bpremiers?\s+diagnostics?\b", a.folded):
        a.order.insert(0, ("date_visite", False))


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
    for detector in spec.detectors:
        detector(a, dictionary)

    where = exp.and_(*a.conditions) if a.conditions else None
    understood = bool(a.conditions or a.group or a.count)
    query: exp.Select
    if a.group:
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
        head = f"Nombre de diagnostics par {label}"
    elif a.count:
        query = exp.select(exp.alias_(exp.Count(this=exp.Star()), "nombre")).from_(view_name)
        if where is not None:
            query = query.where(where)
        head = "Nombre de diagnostics"
    else:
        query = exp.select(*[exp.column(c) for c in spec.columns_for(a.types)]).from_(view_name)
        if where is not None:
            query = query.where(where)
        order = a.order or [("date_visite", True)]
        seen: set[str] = set()
        for col, desc in order:
            if col not in seen:
                seen.add(col)
                query = query.order_by(exp.Ordered(this=exp.column(col), desc=desc), copy=False)
        if not understood:
            query = query.limit(GENERAL_LIMIT)
        elif a.limit:
            query = query.limit(a.limit)
        head = "Diagnostics"

    if not understood:
        reformulation = (
            "Je n'ai reconnu aucun critère précis dans votre question : voici, à titre "
            f"indicatif, les {GENERAL_LIMIT} diagnostics les plus récents (requête générale "
            "bornée). Précisez par exemple un type de diagnostic, une ville, une classe "
            "énergie ou une échéance."
        )
    else:
        reformulation = f"J'ai compris : {head}"
        if a.phrases:
            reformulation += " — " + ", ".join(a.phrases)
        if a.limit == 1 and not (a.group or a.count):
            reformulation += " (le plus récent uniquement)"
        reformulation += "."
        if a.notes:
            reformulation += " Attention : " + " ; ".join(a.notes) + "."
    return Traduction(
        sql=query.sql(dialect=dialect),
        reformulation=reformulation,
        source="mock",
        comprise=understood,
    )
