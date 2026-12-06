"""French question → SQL on ``v_diagnostics_complets`` (SPEC §7).

Two providers:

* ``mock`` — deterministic, offline, rule-based understanding of common French phrasings
  (diagnostic type, DPE classes, city, postcode, expiry window, validity, asbestos presence,
  anomalies, counts, group-by, partial address…). It always explains what it understood.
* ``litellm`` — an LLM receives the view schema, the dictionary of real values and strict
  rules, and must answer ``{"sql": …, "reformulation": …}``.

Whatever the provider, the SQL is *untrusted*: it always goes through
:func:`diagbase.nlsql.guard.check_sql` before execution. Generated SQL is kept portable
between PostgreSQL and SQLite (``expire_dans_jours`` / ``est_valide`` columns instead of
date functions).
"""

from __future__ import annotations

import json
import re
import unicodedata
from dataclasses import dataclass, field
from typing import Any

from sqlglot import exp

from diagbase.config import Settings
from diagbase.nlsql.expert import DEFAULT_COLUMNS, LIKE_ESCAPE
from diagbase.views import VIEW_COLUMNS, VIEW_NAME

GENERAL_LIMIT = 50


@dataclass(frozen=True)
class Traduction:
    sql: str
    reformulation: str
    source: str
    comprise: bool = True


class TraductionError(Exception):
    """The question could not be translated (provider failure, unusable answer)."""


def translate(
    question: str,
    dictionary: dict[str, Any],
    settings: Settings,
    dialect: str | None = None,
) -> Traduction:
    """Translate a French question into SQL with the configured provider."""
    if not question or not question.strip():
        raise TraductionError("La question est vide.")
    d = dialect or dialect_of(settings.database_url)
    provider = (settings.ai_provider or "mock").lower()
    if provider == "mock":
        return translate_mock(question, dictionary, d)
    if provider == "litellm":
        return translate_litellm(question, dictionary, settings, d)
    raise TraductionError(f"Fournisseur IA inconnu : « {settings.ai_provider} ».")


def dialect_of(url: str) -> str:
    return "postgres" if url.startswith("postgres") else "sqlite"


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


def _key(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", fold(text)).strip()


def _like_escape(text: str) -> str:
    for ch in (LIKE_ESCAPE, "%", "_"):
        text = text.replace(ch, LIKE_ESCAPE + ch)
    return text


def _ou(values: list[str]) -> str:
    if len(values) <= 1:
        return "".join(values)
    return ", ".join(values[:-1]) + " ou " + values[-1]


def _eq_or_in(column: str, values: list[str]) -> exp.Expression:
    col = exp.column(column)
    if len(values) == 1:
        return col.eq(exp.Literal.string(values[0]))
    return col.isin(*[exp.Literal.string(v) for v in values])


# ======================================================================================
# Rule-based mock

TYPE_PATTERNS: list[tuple[str, str, str]] = [
    (
        "DPE",
        r"\bdpe\b|performance energetique|classes?\s+energ|etiquettes?\s+(?:energ|ges)"
        r"|passoires?|consommation energetique|\bges\b|gaz a effet de serre",
        "DPE",
    ),
    ("AMIANTE", r"\bamiante\b", "amiante"),
    ("PLOMB", r"\bplomb\b|\bcrep\b", "plomb (CREP)"),
    ("ELECTRICITE", r"electri", "électricité"),
    ("GAZ", r"\bgaz\b(?!\s+a\s+effet\s+de\s+serre)", "gaz"),
    ("TERMITES", r"\btermites?\b", "termites"),
    (
        "ERP",
        r"\berp\b|etats? des risques|risques et pollutions|sismicite",
        "état des risques (ERP)",
    ),
    ("CARREZ", r"\bcarrez\b|superficie privative", "mesurage Carrez"),
]

TYPE_BIEN_PATTERNS: list[tuple[str, str, str]] = [
    ("APPARTEMENT", r"\bappartements?\b|\bappart\b", "appartements"),
    ("MAISON", r"\bmaisons?\b|\bpavillons?\b", "maisons"),
    ("LOCAL", r"\blocal\b|\blocaux\b|\bcommerces?\b", "locaux"),
    ("IMMEUBLE", r"\b(?:les|des)\s+immeubles\b|\bimmeubles?\s+entiers?\b", "immeubles"),
]

GROUP_PATTERNS: list[tuple[str, str, str]] = [
    (r"par\s+types?\s+de\s+biens?", "type_bien", "type de bien"),
    (r"par\s+types?(?:\s+de\s+diagnostics?)?", "type_diagnostic", "type de diagnostic"),
    (r"par\s+(?:villes?|communes?)", "ville", "ville"),
    (r"par\s+codes?\s+postal|par\s+codes?\s+postaux", "code_postal", "code postal"),
    (r"par\s+classes?\s+ges", "classe_ges", "classe GES"),
    (r"par\s+classes?(?:\s+energ\w*)?|par\s+etiquettes?", "classe", "classe énergie"),
    (r"par\s+diagnostiqueurs?|par\s+cabinets?", "diagnostiqueur", "diagnostiqueur"),
    (r"par\s+verdicts?|par\s+resultats?", "verdict", "verdict"),
]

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
_NUM = r"\d+|" + "|".join(NUM_WORDS)
UNIT_DAYS = {"jour": 1, "semaine": 7, "mois": 30, "an": 365, "annee": 365}

CLASS_LIST = r"[a-g](?:\s*(?:,|ou|et|/)\s*[a-g])*"
CLASS_RE = re.compile(
    r"\b(?P<kw>classes?|classees?|classes?\s+energ\w*|etiquettes?(?:\s+energ\w*)?"
    r"|classes?\s+ges|etiquettes?\s+ges|dpe|ges|note)\s+"
    r"(?:(?:energie|energetique|ges|de|du|en|dpe)\s+)*(?P<list>" + CLASS_LIST + r")\b"
)
UPPER_CLASS_LIST_RE = re.compile(r"(?<![\w'])([A-G](?:\s*(?:,|ou|et|/)\s*[A-G])+)(?![\w'])")

EXPIRY_RE = re.compile(
    r"(?:expir\w*|perim\w*|a\s+renouveler|fin\s+de\s+validite)\s+"
    r"(?:(?:d'ici|dans|sous|avant|en\s+moins\s+de|au\s+cours\s+des?)\s+)"
    r"(?:moins\s+de\s+)?"
    r"(?:(?:les|l'|la|le|un\s+delai\s+de)\s*)?"
    r"(?:(?P<n1>" + _NUM + r")\s+)?(?:prochain(?:e)?s?\s+)?"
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

ABSENCE_RE = re.compile(
    r"\b(?:absence|absente?s?|negatifs?|negatives?|sans\s+(?:amiante|plomb|termites?)"
    r"|pas\s+d'(?:amiante)|pas\s+de\s+(?:plomb|termites?))\b"
)
PRESENCE_RE = re.compile(
    r"\b(?:presence|presente?s?|reperee?s?|detectee?s?|positifs?|positives?|contenant"
    r"|contient|contiennent|avec\s+(?:de\s+l'\s*)?(?:amiante|plomb|termites?))\b"
)
NO_ANOMALY_RE = re.compile(r"\bsans\s+anomalies?\b|\baucune\s+anomalie\b|\bconformes?\b")
ANOMALY_RE = re.compile(r"\banomalies?\b|\bnon[\s-]+conformes?\b|\bdefauts?\b")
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


@dataclass
class _Analyse:
    question: str
    folded: str
    conditions: list[exp.Expression] = field(default_factory=list)
    phrases: list[str] = field(default_factory=list)
    types: list[str] = field(default_factory=list)
    order: list[tuple[str, bool]] = field(default_factory=list)  # (column, desc)
    limit: int | None = None
    count: bool = False
    group: tuple[str, str] | None = None
    notes: list[str] = field(default_factory=list)

    def add(self, cond: exp.Expression, phrase: str) -> None:
        self.conditions.append(cond)
        self.phrases.append(phrase)


def _number(token: str | None) -> int:
    if not token:
        return 1
    if token.isdigit():
        return int(token)
    return NUM_WORDS.get(token, 1)


def _unit(token: str) -> str:
    for unit in ("jour", "semaine", "mois", "annee"):
        if token.startswith(unit):
            return unit
    return "an"


def _detect_types(a: _Analyse) -> None:
    labels = []
    for code, pattern, label in TYPE_PATTERNS:
        if re.search(pattern, a.folded):
            a.types.append(code)
            labels.append(label)
    if a.types:
        a.add(_eq_or_in("type_diagnostic", a.types), _ou(labels))


def _detect_classes(a: _Analyse) -> None:
    found: list[str] = []
    ges = False
    for m in CLASS_RE.finditer(a.folded):
        letters = re.findall(r"[a-g]", m.group("list"))
        if len(letters) == 1:
            # A lone lower-case letter is ambiguous ("DPE à Valbrune" ≠ class A): accept it
            # only upper-case, or after an explicit "classe"/"étiquette" and if it is not "a".
            original = a.question[m.start("list") : m.end("list")]
            explicit = m.group("kw").startswith(("class", "etiquette")) and letters[0] != "a"
            if not (original.isupper() or explicit):
                continue
        ges = ges or "ges" in m.group(0)
        found.extend(letters)
    for m in UPPER_CLASS_LIST_RE.finditer(a.question):
        found.extend(re.findall(r"[a-g]", m.group(1).lower()))
    if re.search(r"\bpassoires?\b", a.folded):
        found.extend(["f", "g"])
    classes = sorted({c.upper() for c in found})
    if not classes:
        return
    if "DPE" not in a.types:
        a.types.append("DPE")
        a.add(_eq_or_in("type_diagnostic", ["DPE"]), "DPE")
    column = "classe_ges" if ges else "classe"
    label = "classe GES" if ges else "classe énergie"
    a.add(_eq_or_in(column, classes), f"de {label} {_ou(classes)}")


def _detect_cities(a: _Analyse, dictionary: dict[str, Any]) -> None:
    villes = [str(v) for v in _values(dictionary, "ville")]
    space = f" {_key(a.question)} "
    found: list[str] = []
    for ville in sorted(villes, key=lambda v: -len(_key(v))):
        k = _key(ville)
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
        a.add(_eq_or_in("ville", found), f"à {_ou(found)}")
        return
    # A capitalised name after "à" that is not a known city: filter anyway (honest empty
    # result) and say so.
    for m in UNKNOWN_CITY_RE.finditer(a.question):
        name = m.group(1).strip()
        if re.fullmatch(r"[A-G]", name) or any(
            re.search(pattern, fold(name)) for _, pattern, _ in TYPE_PATTERNS
        ):
            continue
        a.add(_eq_or_in("ville", [name]), f"à {name}")
        a.notes.append(f"aucune ville « {name} » n'est connue dans la base")
        return


def _detect_place(a: _Analyse, dictionary: dict[str, Any]) -> None:
    cps = list(dict.fromkeys(CP_RE.findall(a.folded)))
    if cps:
        a.add(_eq_or_in("code_postal", cps), f"code postal {_ou(cps)}")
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
    for code, pattern, label in TYPE_BIEN_PATTERNS:
        if re.search(pattern, a.folded):
            biens.append(code)
            labels.append(label)
    if biens:
        a.add(_eq_or_in("type_bien", biens), f"pour des {_ou(labels)}")
    space = f" {_key(a.question)} "
    noms = [str(n) for n in _values(dictionary, "diagnostiqueur") if f" {_key(str(n))} " in space]
    if noms:
        a.add(_eq_or_in("diagnostiqueur", noms), f"réalisés par {_ou(noms)}")
    lot = LOT_RE.search(a.folded)
    if lot:
        value = a.question[lot.start(1) : lot.end(1)]
        a.add(_eq_or_in("lot", [value]), f"lot {value}")
    addr = ADDRESS_RE.search(a.folded)
    if addr:
        original = a.question.lower()
        pieces = []
        if addr.group("num"):
            pieces.append(re.sub(r"[\s,]+", "", original[addr.start("num") : addr.end("num")]))
        voie = original[addr.start("voie") : addr.end("nom")]
        pieces.append(re.sub(r"\s+", " ", voie).strip())
        pattern = "%" + "%".join(_like_escape(p) for p in pieces) + "%"
        cond = exp.Escape(
            this=exp.Like(
                this=exp.Lower(this=exp.column("adresse")), expression=exp.Literal.string(pattern)
            ),
            expression=exp.Literal.string(LIKE_ESCAPE),
        )
        a.add(cond, f"dont l'adresse contient « {' '.join(pieces)} »")


def _detect_validity(a: _Analyse) -> None:
    m = EXPIRY_RE.search(a.folded)
    if m:
        n = _number(m.group("n1"))
        unit = _unit(m.group("unit"))
        days = n * UNIT_DAYS.get(unit, 30)
        unit_label = {"jour": "jour", "semaine": "semaine", "mois": "mois"}.get(unit, "an")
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


def _detect_results(a: _Analyse) -> None:
    binaires = {"AMIANTE", "PLOMB", "TERMITES"}
    if ABSENCE_RE.search(a.folded):
        a.add(exp.column("resultat_binaire").eq(exp.false()), "avec absence constatée")
    elif PRESENCE_RE.search(a.folded) and (not a.types or set(a.types) & binaires):
        a.add(exp.column("resultat_binaire").eq(exp.true()), "avec présence constatée")
    if NO_ANOMALY_RE.search(a.folded):
        a.add(exp.column("verdict").eq(exp.Literal.string("sans anomalie")), "sans anomalie")
    elif ANOMALY_RE.search(a.folded):
        a.add(
            exp.GT(this=exp.column("nb_anomalies"), expression=exp.Literal.number(0)),
            "avec au moins une anomalie",
        )


def _detect_years(a: _Analyse) -> None:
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


def _detect_shape(a: _Analyse) -> None:
    a.count = bool(COUNT_RE.search(a.folded))
    for pattern, column, label in GROUP_PATTERNS:
        if re.search(r"\b" + pattern + r"\b", a.folded):
            a.group = (column, label)
            break
    if re.search(r"\b(?:le|la)\s+(?:dernier|derniere|plus\s+recente?)\b", a.folded):
        a.order.insert(0, ("date_visite", True))
        a.limit = 1
    elif re.search(r"\bplus\s+ancien(?:ne)?s?\b|\bpremiers?\s+diagnostics?\b", a.folded):
        a.order.insert(0, ("date_visite", False))


def _values(dictionary: dict[str, Any], column: str) -> list[Any]:
    valeurs = dictionary.get("valeurs", dictionary) if isinstance(dictionary, dict) else {}
    values = valeurs.get(column, []) if isinstance(valeurs, dict) else []
    return list(values) if isinstance(values, list | tuple) else []


def translate_mock(question: str, dictionary: dict[str, Any], dialect: str) -> Traduction:
    """Deterministic rule-based translation (no network)."""
    a = _Analyse(question=question.strip(), folded=fold(question.strip()))
    _detect_types(a)
    _detect_classes(a)
    _detect_cities(a, dictionary)
    _detect_place(a, dictionary)
    _detect_validity(a)
    _detect_results(a)
    _detect_years(a)
    _detect_shape(a)

    where = exp.and_(*a.conditions) if a.conditions else None
    understood = bool(a.conditions or a.group or a.count)
    query: exp.Select
    if a.group:
        column, label = a.group
        query = exp.select(
            exp.column(column), exp.alias_(exp.Count(this=exp.Star()), "nombre")
        ).from_(VIEW_NAME)
        if where is not None:
            query = query.where(where)
        query = query.group_by(exp.column(column)).order_by(
            exp.Ordered(this=exp.column("nombre"), desc=True),
            exp.Ordered(this=exp.column(column), desc=False),
        )
        head = f"Nombre de diagnostics par {label}"
    elif a.count:
        query = exp.select(exp.alias_(exp.Count(this=exp.Star()), "nombre")).from_(VIEW_NAME)
        if where is not None:
            query = query.where(where)
        head = "Nombre de diagnostics"
    else:
        query = exp.select(*[exp.column(c) for c in _columns(a.types)]).from_(VIEW_NAME)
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


def _columns(types: list[str]) -> list[str]:
    cols = list(DEFAULT_COLUMNS)
    extra: list[str] = []
    if "DPE" in types:
        extra += ["valeur", "unite", "classe_ges"]
    if set(types) & {"AMIANTE", "PLOMB", "TERMITES"}:
        extra += ["resultat_binaire"]
    if "PLOMB" in types:
        extra += ["valeur", "unite"]
    if set(types) & {"ELECTRICITE", "GAZ"}:
        extra += ["nb_points_controle", "nb_anomalies"]
    if "ERP" in types:
        extra += ["zone_sismicite", "resultat_binaire"]
    if "CARREZ" in types:
        extra += ["valeur", "unite"]
    for c in extra:
        if c not in cols:
            cols.append(c)
    return cols


# ======================================================================================
# LLM provider (litellm)

PROMPT_RULES = """Règles impératives :
1. Produis UNE seule requête SELECT, sur la vue {vue} UNIQUEMENT (aucune autre table, aucun
   schéma, aucune sous-requête vers une autre table).
2. Jamais d'INSERT/UPDATE/DELETE/DDL, ni de fonction système, ni de commentaire SQL.
3. SQL portable PostgreSQL ET SQLite : pas de fonction de date spécifique. Pour les échéances,
   utilise la colonne expire_dans_jours (ex. « expire dans 3 mois » →
   expire_dans_jours BETWEEN 0 AND 90) ; pour la validité, est_valide = TRUE / FALSE.
   Pour une recherche de texte partielle : LOWER(colonne) LIKE '%texte en minuscules%'.
4. Utilise les valeurs EXACTES du dictionnaire ci-dessous (villes, types, classes…).
5. Si la question demande un nombre, utilise COUNT(*) AS nombre (avec GROUP BY si « par … »).
6. Ajoute toujours un LIMIT (au plus {limite}).
7. N'invente rien : si la question est ambiguë, choisis l'interprétation la plus prudente et
   dis-le dans la reformulation.
Réponds UNIQUEMENT par un objet JSON : {{"sql": "...", "reformulation": "..."}} où
« reformulation » explique en une ou deux phrases, en français, ce que tu as compris."""


def system_prompt(dictionary: dict[str, Any], dialect: str, max_rows: int = 500) -> str:
    colonnes = "\n".join(f"- {name} : {desc}" for name, desc in VIEW_COLUMNS.items())
    dico = json.dumps(dictionary, ensure_ascii=False, default=str)
    if len(dico) > 12000:
        dico = dico[:12000] + "…"
    moteur = "PostgreSQL" if dialect == "postgres" else "SQLite"
    return (
        "Tu traduis des questions en français sur des diagnostics immobiliers en SQL.\n"
        f"Base cible : {moteur} (le SQL doit aussi fonctionner sur l'autre moteur).\n\n"
        f"Vue autorisée : {VIEW_NAME}\nColonnes :\n{colonnes}\n\n"
        f"Dictionnaire des valeurs réelles (JSON) :\n{dico}\n"
        "(« alias » : mots que les utilisateurs emploient pour une valeur réelle, validés ; "
        "utilise la valeur réelle.)\n\n" + PROMPT_RULES.format(vue=VIEW_NAME, limite=max_rows)
    )


def _extract_json(content: str) -> dict[str, Any]:
    text = content.strip()
    fence = re.search(r"```(?:json)?\s*(.*?)```", text, re.S)
    if fence:
        text = fence.group(1).strip()
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        start, end = text.find("{"), text.rfind("}")
        if start < 0 or end <= start:
            raise TraductionError(
                "La réponse de l'IA n'est pas un objet JSON exploitable."
            ) from None
        try:
            data = json.loads(text[start : end + 1])
        except json.JSONDecodeError as e:
            raise TraductionError("La réponse de l'IA n'est pas un JSON valide.") from e
    if not isinstance(data, dict):
        raise TraductionError("La réponse de l'IA n'est pas un objet JSON.")
    return data


def translate_litellm(
    question: str, dictionary: dict[str, Any], settings: Settings, dialect: str
) -> Traduction:
    import litellm

    messages = [
        {"role": "system", "content": system_prompt(dictionary, dialect, settings.sql_max_rows)},
        {"role": "user", "content": question.strip()},
    ]
    try:
        response = litellm.completion(
            model=settings.ai_model,
            messages=messages,
            temperature=settings.ai_temperature,
            timeout=settings.ai_timeout_s,
        )
        content = response.choices[0].message.content or ""
    except Exception as e:
        raise TraductionError(
            f"Le service d'IA n'a pas pu traduire la question ({type(e).__name__})."
        ) from e
    data = _extract_json(str(content))
    sql = data.get("sql")
    if not isinstance(sql, str) or not sql.strip():
        raise TraductionError("L'IA n'a pas fourni de requête SQL.")
    reformulation = data.get("reformulation")
    if not isinstance(reformulation, str) or not reformulation.strip():
        reformulation = "(L'IA n'a pas fourni de reformulation.)"
    return Traduction(sql=sql.strip(), reformulation=reformulation.strip(), source="litellm")
