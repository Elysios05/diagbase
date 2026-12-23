"""Extraction: prompt wording, type detection and mock reader of the roadworthiness tests.

The mock reader (``read_mock``, used by the ``mock`` provider, no network) reads the
« label value » lines with the generic :class:`~diagbase.extraction.lecture_mock.Document`
and the defects by pattern, between the « Défaillances constatées » title and the « Résultat »
section. A defect row is « code, wording, location, gravity » in one of three shapes:

- grid cells (``D07 | Feu stop inopérant | Arrière gauche Majeure``): the text layer splits the
  grid on its ``Code | Libellé | Localisation`` headers (:data:`pdftext.GRID_HEADERS`); the
  gravity column has no grid header, so its word ends the last cell;
- dash separators (``D07 - Feu stop inopérant - Arrière gauche - MAJEURE``);
- one run of words, when a scan lost the cells: the location is then split off only when the
  row ends with one of the locations our documents write (:data:`types.LOCALISATIONS`).

Absolute rule: nothing is invented. The verdict is read as written, never deduced from the
defects; a verdict or a gravity that is not exactly one of the written forms is left empty with
a « verdict illisible » alert (the report goes to review); a code that cannot be read is left
empty with an alert, never guessed.
"""

from __future__ import annotations

import re
from typing import Any

from diagbase.domaines.controle_technique.types import LOCALISATIONS
from diagbase.extraction.domaine import DetectionRule, ExtractionSpec
from diagbase.extraction.lecture_mock import (
    UNREADABLE_KEY,
    UNREADABLE_VERDICT,
    Document,
    fold,
    normalize_code,
    parse_date,
    parse_mesure,
    unread_alert,
)
from diagbase.normalisation import normalize_key

INTRO = "Tu extrais des données de procès-verbaux de contrôle technique de véhicules légers."
DEDUCTION_EXAMPLES = (
    "pas de résultat déduit des défaillances, pas de défaillance déduite du résultat, pas de "
    "gravité devinée d'après le libellé"
)
VERDICT_EXAMPLES = "résultat du contrôle, gravité d'une défaillance"

_COMMUNES = (
    "Recopie le véhicule (immatriculation, VIN, marque, modèle, catégorie, énergie, date de "
    "première immatriculation, kilométrage avec son unité telle qu'écrite : km ou mi), le centre "
    "(raison sociale telle qu'imprimée, n° d'agrément, contrôleur et son n° d'agrément, adresse, "
    "ville), la date du contrôle et la date limite de contre-visite. Dans resultat : verdict = "
    "le résultat écrit (FAVORABLE, DEFAVORABLE_MAJEURE ou DEFAVORABLE_CRITIQUE), recopié tel "
    "qu'écrit même s'il ne correspond pas aux défaillances ; defaillances = chaque défaillance "
    "listée (code, libellé, gravité MINEURE, MAJEURE ou CRITIQUE, localisation), sans en "
    "ajouter ni en retirer. Un écart entre le résultat et les défaillances se signale dans "
    "alertes, il ne se corrige jamais."
)
INSTRUCTIONS: dict[str, str] = {
    "CT_PERIODIQUE": f"Contrôle technique périodique. {_COMMUNES} controle_initial vaut null.",
    "CT_CONTRE_VISITE": (
        f"Contre-visite de contrôle technique. {_COMMUNES} controle_initial = date du contrôle "
        "initial telle qu'écrite (null si elle n'est pas imprimée)."
    ),
}

# The title is the type alone on its line: an invoice from a garage or a diagnostic that
# mentions a roadworthiness test never has such a line.
RULES: tuple[DetectionRule, ...] = (
    DetectionRule(r"(?m)^\W*contre.visite\W*$", "CT_CONTRE_VISITE", 12),
    DetectionRule(r"controle initial", "CT_CONTRE_VISITE", 4),
    DetectionRule(r"(?m)^\W*controle technique periodique\W*$", "CT_PERIODIQUE", 12),
    DetectionRule(r"defaillances constatees|kilometrage releve", "CT_PERIODIQUE", 2),
)
EXCLUDED: tuple[str, ...] = ()

# --- Mock reader -------------------------------------------------------------------------------

# field -> labels of the two layouts. Keys carry the ``ct_`` prefix: the reading views shared
# by all domains never mix them with another domain's.
LABELS: dict[str, list[str]] = {
    "ct_immatriculation": ["Immatriculation", "N° d'immatriculation"],
    "ct_vin": ["N° d'identification (VIN)", "VIN"],
    "ct_marque": ["Marque", "Constructeur"],
    "ct_modele": ["Modèle", "Dénomination commerciale"],
    "ct_categorie": ["Catégorie", "Genre"],
    "ct_energie": ["Énergie", "Carburant"],
    "ct_premiere_immat": ["Date de première immatriculation", "1re mise en circulation"],
    "ct_kilometrage": ["Kilométrage relevé", "Compteur"],
    "ct_centre": ["Centre de contrôle", "Installation"],
    "ct_agrement": ["N° d'agrément du centre", "Agrément installation"],
    "ct_controleur": ["Contrôleur", "Technicien"],
    "ct_agrement_controleur": ["N° d'agrément du contrôleur", "Agrément technicien"],
    "ct_adresse": ["Adresse du centre", "Implantation"],
    "ct_ville": ["Ville du centre", "Commune du centre"],
    "ct_date": ["Date du contrôle", "Contrôlé le"],
    "ct_date_limite": ["Date limite de contre-visite", "Contre-visite avant le"],
    "ct_initial": ["Date du contrôle initial", "Contrôle initial du"],
    "ct_verdict": ["Résultat du contrôle", "Résultat"],
}

# Output field (last segment of its path) -> key of LABELS, for localisation.
FIELD_LABELS: dict[str, str] = {
    "immatriculation": "ct_immatriculation",
    "vin": "ct_vin",
    "marque": "ct_marque",
    "modele": "ct_modele",
    "categorie": "ct_categorie",
    "energie": "ct_energie",
    "date_premiere_immatriculation": "ct_premiere_immat",
    "kilometrage": "ct_kilometrage",
    "raison_sociale": "ct_centre",
    "numero_agrement": "ct_agrement",
    "controleur": "ct_controleur",
    "numero_agrement_controleur": "ct_agrement_controleur",
    "adresse": "ct_adresse",
    "ville": "ct_ville",
    "date_controle": "ct_date",
    "date_limite_contre_visite": "ct_date_limite",
    "controle_initial": "ct_initial",
    "verdict": "ct_verdict",
}

# Controlled value -> how our two layouts write it.
WRITTEN_FORMS: dict[str, list[str]] = {
    "FAVORABLE": ["Favorable", "FAVORABLE"],
    "DEFAVORABLE_MAJEURE": ["Défavorable (défaillances majeures)", "DÉFAVORABLE MAJEURE"],
    "DEFAVORABLE_CRITIQUE": ["Défavorable (défaillances critiques)", "DÉFAVORABLE CRITIQUE"],
    "MINEURE": ["Mineure", "MINEURE"],
    "MAJEURE": ["Majeure", "MAJEURE"],
    "CRITIQUE": ["Critique", "CRITIQUE"],
}
VERDICT_FORMS: dict[str, str] = {
    normalize_key(form): value
    for value in ("FAVORABLE", "DEFAVORABLE_MAJEURE", "DEFAVORABLE_CRITIQUE")
    for form in WRITTEN_FORMS[value]
}
GRAVITY_FORMS: dict[str, str] = {
    normalize_key(form): value
    for value in ("MINEURE", "MAJEURE", "CRITIQUE")
    for form in WRITTEN_FORMS[value]
}

CODE_LETTERS = "D"
SEPARATOR_RE = re.compile(r"\s+[-–—]\s+")
SPECK_RE = re.compile(r"^[^\w]+$")  # a token of OCR specks or borders
SECTION_START = "defaillances constatees"
SECTION_END = "resultat"
SKIPPED_ROWS = ("aucune defaillance", "[page", "document fictif")
LOCATION_KEYS: list[tuple[list[str], str]] = sorted(
    ((normalize_key(loc).split(), loc) for loc in LOCALISATIONS), key=lambda x: -len(x[0])
)
PLATE_RE = re.compile(r"\b[A-Z]{2}-\d{3}-[A-Z]{2}\b")
VIN_RE = re.compile(r"[A-Z0-9]{17}")
AGREEMENT_RE = re.compile(r"\bZ\d{2}[CT]\d{3,4}\b")
REQUIRED_ALERTS = (
    "vehicule.immatriculation",
    "vehicule.vin",
    "vehicule.kilometrage",
    "centre.numero_agrement",
    "date_controle",
)


def _plate(raw: str | None) -> str | None:
    if not raw:
        return None
    m = PLATE_RE.search(raw.upper())
    return m.group(0) if m else raw


def _vin(raw: str | None) -> str | None:
    if not raw:
        return None
    m = VIN_RE.search(raw.upper().replace(" ", ""))
    return m.group(0) if m else raw


def _agreement(raw: str | None) -> str | None:
    if not raw:
        return None
    m = AGREEMENT_RE.search(raw.upper().replace(" ", ""))
    return m.group(0) if m else raw


LEFTOVER_WORDS = frozenset({"du", "controle"})


def verdict_key(raw: str) -> str:
    """Normalised verdict with what OCR may leave before it dropped: the end of its label
    (« du contrôle ») and specks (« oo »). The rest must still be exactly a written form:
    « contrôle Favorable » is FAVORABLE, « avorable » is unreadable."""
    words = normalize_key(raw).split()
    while words and (words[0] in LEFTOVER_WORDS or len(words[0]) <= 2):
        words.pop(0)
    return " ".join(words)


def read_verdict(doc: Document, alertes: list[str]) -> str | None:
    """The written verdict, only when it is exactly one of the written forms."""
    raw = doc.get("ct_verdict")
    if not raw:
        alertes.append("champ attendu introuvable : resultat.verdict")
        return None
    value = VERDICT_FORMS.get(verdict_key(raw))
    if value is None:
        alertes.append(f"{UNREADABLE_VERDICT}resultat.verdict (lu « {raw.strip()} »)")
    return value


def _split_location(text: str) -> tuple[str, str | None]:
    """« Feu stop inopérant Arrière gauche » -> (« Feu stop inopérant », « Arrière gauche »)
    when the text ends with a location our documents write; otherwise (text, None)."""
    words = text.split()
    keys = normalize_key(text).split()
    for loc_keys, loc in LOCATION_KEYS:
        n = len(loc_keys)
        if len(keys) > n and len(words) > n and keys[-n:] == loc_keys:
            return " ".join(words[:-n]), loc
    return text, None


def _clean(text: str) -> str:
    tokens = [t for t in text.split() if not SPECK_RE.match(t)]
    return " ".join(tokens).strip(" .:;,'\"")


def read_defect(line: str, alertes: list[str]) -> dict[str, Any] | None:
    """One defect row, or ``None`` when the line is not a defect row (see the module doc)."""
    if "|" in line:
        parts = [_clean(p) for p in line.split("|")]
        separated = True
    else:
        parts = [_clean(p) for p in SEPARATOR_RE.split(line.strip())]
        separated = len(parts) > 1
    parts = [p for p in parts if p]
    if not parts:
        return None
    first = parts[0].split()
    last = parts[-1].split()
    code = normalize_code(first[0], CODE_LETTERS)
    gravite = GRAVITY_FORMS.get(normalize_key(last[-1]))
    if code is None and gravite is None:
        return None
    # The code slot: the first token (or the whole first cell when the cells are separated).
    if code is not None or len(first) == 1 or (not separated and len(first[0]) <= 4):
        if code is None:
            alertes.append(f"code de défaillance illisible : « {first[0]} »")
        parts[0] = " ".join(first[1:])
    cle = code or UNREADABLE_KEY
    # The gravity slot: always the last token of the row.
    lu = parts[-1].split()[-1] if parts[-1] else None
    if gravite is None:
        alertes.append(unread_alert("defaillances", cle, "gravite", lu))
    if parts[-1]:
        parts[-1] = " ".join(parts[-1].split()[:-1])
    middle = [p for p in parts if p]
    libelle: str | None
    localisation: str | None
    if not middle:
        libelle, localisation = None, None
    elif len(middle) == 1:
        libelle, localisation = _split_location(middle[0])
    else:
        libelle, localisation = middle[0], " ".join(middle[1:])
    return {"code": code, "libelle": libelle, "gravite": gravite, "localisation": localisation}


def read_defects(lines: list[str], alertes: list[str]) -> list[dict[str, Any]]:
    """The defects listed between the « Défaillances constatées » title and « Résultat »."""
    start = next((i for i, ln in enumerate(lines) if SECTION_START in fold(ln)), None)
    if start is None:
        return []
    out: list[dict[str, Any]] = []
    for line in lines[start + 1 :]:
        folded = fold(line).lstrip(" .|-'")
        if folded.startswith(SECTION_END):
            break
        if folded.startswith(SKIPPED_ROWS) or ("libelle" in folded and "gravite" in folded):
            continue
        row = read_defect(line, alertes)
        if row is not None:
            out.append(row)
    return out


def read_mock(texte: str, type_code: str, ocr: bool) -> dict[str, Any]:
    """Mock reading of a roadworthiness test (``ocr``: the text comes from OCR)."""
    doc = Document(texte, LABELS)
    alertes: list[str] = []
    payload: dict[str, Any] = {
        "type_diagnostic": type_code,
        "vehicule": {
            "immatriculation": _plate(doc.get("ct_immatriculation")),
            "vin": _vin(doc.get("ct_vin")),
            "marque": doc.get("ct_marque"),
            "modele": doc.get("ct_modele"),
            "categorie": doc.get("ct_categorie"),
            "energie": doc.get("ct_energie"),
            "date_premiere_immatriculation": parse_date(doc.get("ct_premiere_immat")),
            "kilometrage": parse_mesure(doc.get("ct_kilometrage")),
        },
        "centre": {
            "raison_sociale": doc.get("ct_centre"),
            "numero_agrement": _agreement(doc.get("ct_agrement")),
            "controleur": doc.get("ct_controleur"),
            "numero_agrement_controleur": _agreement(doc.get("ct_agrement_controleur")),
            "adresse": doc.get("ct_adresse"),
            "ville": doc.get("ct_ville"),
        },
        "date_controle": parse_date(doc.get("ct_date")),
        "date_limite_contre_visite": parse_date(doc.get("ct_date_limite")),
        "controle_initial": parse_date(doc.get("ct_initial")),
        "resultat": {
            "verdict": read_verdict(doc, alertes),
            "defaillances": read_defects(doc.lines, alertes),
        },
    }
    for path in REQUIRED_ALERTS:
        head, _, tail = path.partition(".")
        value = payload[head][tail] if tail else payload[head]
        if not value:
            alertes.append(f"champ attendu introuvable : {path}")
    payload["extrait_justificatif"] = doc.source_line.get("ct_verdict") or (
        doc.lines[0] if doc.lines else ""
    )
    payload["alertes"] = alertes
    return payload


# Double reading (#217): the result and the defects (their severity), read twice when it is on.
CRITICAL_FIELDS: tuple[str, ...] = ("resultat.verdict", "resultat.defaillances")


EXTRACTION = ExtractionSpec(
    intro=INTRO,
    deduction_examples=DEDUCTION_EXAMPLES,
    verdict_examples=VERDICT_EXAMPLES,
    instructions=INSTRUCTIONS,
    rules=RULES,
    excluded=EXCLUDED,
    read_mock=read_mock,
    reading_labels=LABELS,
    field_labels=FIELD_LABELS,
    written_forms=WRITTEN_FORMS,
    vocabulary_fields=frozenset({"verdict", "gravite"}),
    critical_fields=CRITICAL_FIELDS,
)
