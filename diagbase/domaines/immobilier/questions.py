"""Questions: rules of the mock translator, examples, dictionary and expert columns.

The real estate rules (document types, kinds of property, groupings, energy classes,
presence / absence and anomalies, columns shown per type) moved here from
:mod:`diagbase.nlsql.translator` in P1-7, unchanged; the generic detectors (cities, places,
validity, years, shape) stay in the engine :mod:`diagbase.nlsql.moteur` and are bound here
to the domain's patterns. :data:`QUESTIONS` lists the detectors in the order the translator
always ran them.
"""

from __future__ import annotations

import re
from typing import Any

from sqlglot import exp

from diagbase.nlsql import moteur
from diagbase.nlsql.domaine import Analysis, QuestionSpec, Wording
from diagbase.nlsql.moteur import eq_or_in, ou

SUBJECT = "des diagnostics immobiliers"

# Words of the engine's reformulation, and the order of a list when the question gives none.
WORDING = Wording(
    noun="diagnostics",
    latest="diagnostics les plus récents",
    only_latest="le plus récent uniquement",
    hint=(
        "Précisez par exemple un type de diagnostic, une ville, une classe énergie ou une échéance."
    ),
)
DEFAULT_ORDER: tuple[tuple[str, bool], ...] = (("date_visite", True),)

# Columns whose distinct values are listed in the dictionary, in prompt order.
DICTIONARY_COLUMNS: tuple[str, ...] = (
    "type_diagnostic",
    "ville",
    "code_postal",
    "classe",
    "classe_ges",
    "type_bien",
    "diagnostiqueur",
    "verdict",
)
DATE_COLUMNS: tuple[str, ...] = ("date_visite", "date_validite")

# Columns shown by default (expert mode, and before the per-type columns of the mock).
DEFAULT_COLUMNS: tuple[str, ...] = (
    "diagnostic_id",
    "type_diagnostic",
    "date_visite",
    "date_validite",
    "est_valide",
    "expire_dans_jours",
    "verdict",
    "classe",
    "adresse",
    "code_postal",
    "ville",
    "lot",
    "type_bien",
    "diagnostiqueur",
)

# Text columns whose spelling variants are offered when a filter finds little.
VARIANT_COLUMNS: tuple[str, ...] = ("ville", "diagnostiqueur", "type_bien", "type_diagnostic")

# Example questions shown when the text matches (placeholders ``{ville}`` use a real city).
QUESTIONS_TYPES: tuple[str, ...] = (
    "Combien de diagnostics sont enregistrés ?",
    "Quels DPE de classe F ou G ?",
    "Quels diagnostics amiante sont positifs ?",
    "Quels diagnostics expirent dans les 3 prochains mois ?",
    "Combien de diagnostics par ville ?",
    "Quels diagnostics sont incomplets ?",
    "Quels diagnostics électricité présentent des anomalies ?",
    "Quels diagnostics plomb sont non conformes ?",
    "Quels diagnostics termites ont été réalisés cette année ?",
    "Quelle est la répartition des DPE par classe ?",
    "Quels DPE à {ville} ?",
    "Combien de diagnostics à {ville} ?",
)

# ======================================================================================
# Mock rules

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

CLASS_LIST = r"[a-g](?:\s*(?:,|ou|et|/)\s*[a-g])*"
CLASS_RE = re.compile(
    r"\b(?P<kw>classes?|classees?|classes?\s+energ\w*|etiquettes?(?:\s+energ\w*)?"
    r"|classes?\s+ges|etiquettes?\s+ges|dpe|ges|note)\s+"
    r"(?:(?:energie|energetique|ges|de|du|en|dpe)\s+)*(?P<list>" + CLASS_LIST + r")\b"
)
UPPER_CLASS_LIST_RE = re.compile(r"(?<![\w'])([A-G](?:\s*(?:,|ou|et|/)\s*[A-G])+)(?![\w'])")

ABSENCE_RE = re.compile(
    r"\b(?:absence|absente?s?|negatifs?|negatives?|sans\s+(?:amiante|plomb|termites?)"
    r"|pas\s+d'(?:amiante)|pas\s+de\s+(?:plomb|termites?))\b"
)
PRESENCE_RE = re.compile(
    r"\b(?:presence|presente?s?|reperee?s?|detectee?s?|positifs?|positives?|contenant"
    r"|contient|contiennent|avec\s+(?:de\s+l'\s*)?(?:amiante|plomb|termites?))\b"
)
CONSTRUCTION_RE = re.compile(
    r"\b(?:construit\w*|construction|bati\w*|edifie\w*)\s+(?P<op>avant|apres|en|depuis)\s+"
    r"(?:l'annee\s+)?(?P<y>\d{4})\b"
)
OLDEST_RE = r"\bplus\s+ancien(?:ne)?s?\b|\bpremiers?\s+diagnostics?\b"
NO_ANOMALY_RE = re.compile(r"\bsans\s+anomalies?\b|\baucune\s+anomalie\b|\bconformes?\b")
ANOMALY_RE = re.compile(r"\banomalies?\b|\bnon[\s-]+conformes?\b|\bdefauts?\b")


def detect_types(a: Analysis, dictionary: dict[str, Any]) -> None:
    labels = []
    for code, pattern, label in TYPE_PATTERNS:
        if re.search(pattern, a.folded):
            a.types.append(code)
            labels.append(label)
    if a.types:
        a.add(eq_or_in("type_diagnostic", a.types), ou(labels))


def detect_classes(a: Analysis, dictionary: dict[str, Any]) -> None:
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
        a.add(eq_or_in("type_diagnostic", ["DPE"]), "DPE")
    column = "classe_ges" if ges else "classe"
    label = "classe GES" if ges else "classe énergie"
    a.add(eq_or_in(column, classes), f"de {label} {ou(classes)}")


def detect_cities(a: Analysis, dictionary: dict[str, Any]) -> None:
    moteur.detect_cities(a, dictionary, TYPE_PATTERNS, column="ville")


def detect_place(a: Analysis, dictionary: dict[str, Any]) -> None:
    """Postcode or department, kind of property, diagnostician, lot and partial address."""
    moteur.detect_postcode(a, "code_postal")
    moteur.detect_patterns(a, TYPE_BIEN_PATTERNS, "type_bien", "pour des")
    moteur.detect_named(a, dictionary, "diagnostiqueur", "réalisés par")
    moteur.detect_lot(a, "lot")
    moteur.detect_address(a, "adresse")


def detect_validity(a: Analysis, dictionary: dict[str, Any]) -> None:
    moteur.detect_validity(a)


def detect_results(a: Analysis, dictionary: dict[str, Any]) -> None:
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


def detect_years(a: Analysis, dictionary: dict[str, Any]) -> None:
    """Year of construction (« construits avant 1949 »), then year of the visit."""
    used: list[tuple[int, int]] = []
    m = CONSTRUCTION_RE.search(a.folded)
    if m:
        used.append(m.span())
        y = int(m.group("y"))
        col, year = exp.column("annee_construction"), exp.Literal.number(y)
        op = m.group("op")
        cond: exp.Expression
        if op == "avant":
            cond, label = exp.LT(this=col, expression=year), f"construits avant {y}"
        elif op == "apres":
            cond, label = exp.GT(this=col, expression=year), f"construits après {y}"
        elif op == "depuis":
            cond, label = exp.GTE(this=col, expression=year), f"construits depuis {y}"
        else:
            cond, label = col.eq(year), f"construits en {y}"
        a.add(cond, label)
    moteur.detect_date_year(a, "date_visite", "visités", skip=used)


def detect_shape(a: Analysis, dictionary: dict[str, Any]) -> None:
    moteur.detect_shape(a, GROUP_PATTERNS, date_column="date_visite", oldest=OLDEST_RE)


def columns_for(types: list[str]) -> list[str]:
    """Columns shown for a list of answers about ``types`` (default columns first)."""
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


QUESTIONS = QuestionSpec(
    subject=SUBJECT,
    examples=QUESTIONS_TYPES,
    dictionary_columns=DICTIONARY_COLUMNS,
    date_columns=DATE_COLUMNS,
    expert_columns=DEFAULT_COLUMNS,
    detectors=(
        detect_types,
        detect_classes,
        detect_cities,
        detect_place,
        detect_validity,
        detect_results,
        detect_years,
        detect_shape,
    ),
    columns_for=columns_for,
    variant_columns=VARIANT_COLUMNS,
    default_order=DEFAULT_ORDER,
    wording=WORDING,
    city_column="ville",
)
