"""Extraction: prompt wording, type detection and mock reader of the residential leases.

Detection: a lease quotes its appendices (energy performance diagnostic, risk statement, lead
report), whose phrases are real estate titles. The title of the lease — a line that starts
with « Contrat de location » or « Bail d'habitation » — therefore has the heaviest weight of
all rules (``TITLE_WEIGHT``): heavier than the highest score any diagnostic type can reach,
even quoted three times. Whether the dwelling is furnished is read on that same title line.

The mock reader (``read_mock``, used by the ``mock`` provider, no network) reads the « label
value » lines with the generic :class:`~diagbase.extraction.lecture_mock.Document`. Labels
carry the ``bail_`` prefix so that the reading views shared by all domains never mix them with
another domain's.

Absolute rule: nothing is invented. A value the reader cannot read is ``null`` with an alert;
a rent is copied with its written period (« €/an » stays yearly), a term with its written unit
(« 3 ans » stays in years): the conversion happens when filing.
"""

from __future__ import annotations

import re
from typing import Any

from diagbase.extraction.domaine import DetectionRule, ExtractionSpec
from diagbase.extraction.lecture_mock import Document, fold, parse_date

INTRO = "Tu extrais des données de baux d'habitation (contrats de location) français."
DEDUCTION_EXAMPLES = (
    "pas de loyer mensuel calculé à partir d'un loyer annuel ; pas de date de fin calculée ; "
    "pas de durée ou de dépôt de garantie devinés d'après le type de bail"
)
VERDICT_EXAMPLES = "loyer, durée, dépôt de garantie, modalité des charges"

_COMMUNES = (
    "Recopie le bailleur (nom tel qu'imprimé, identifiant, adresse), chaque locataire, le "
    "logement (adresse, code postal, ville, type, surface habitable avec son unité, nombre de "
    "pièces, lot), les dates de signature et de prise d'effet, la durée avec son unité telle "
    "qu'écrite (« 3 ans » ou « 36 mois »), le loyer hors charges et les charges avec leur "
    "unité telle qu'écrite (« €/mois » ou « €/an »), la modalité des charges (PROVISION ou "
    "FORFAIT), le dépôt de garantie et l'indice de référence. Ne convertis jamais un loyer "
    "annuel en loyer mensuel et ne calcule pas la date de fin. Les diagnostics annexés (DPE, "
    "état des risques…) ne sont pas à extraire."
)
INSTRUCTIONS: dict[str, str] = {
    "BAIL_VIDE": f"Bail d'habitation d'un logement vide (non meublé). {_COMMUNES}",
    "BAIL_MEUBLE": f"Bail d'habitation d'un logement meublé. {_COMMUNES}",
}

# Heavier than the highest score a diagnostic type can reach (3 x 12 for its title plus 3 x 4
# for its short name, ERP or CARREZ): the lease title always wins over quoted appendices.
TITLE_WEIGHT = 50
_TITLE = r"(?m)^\W*(?:contrat de location|bail d.habitation)\b"
RULES: tuple[DetectionRule, ...] = (
    DetectionRule(_TITLE + r"[^\n]{0,60}\bmeublee?s?\b", "BAIL_MEUBLE", TITLE_WEIGHT),
    DetectionRule(_TITLE + r"(?![^\n]*\bmeublee?s?\b)", "BAIL_VIDE", TITLE_WEIGHT),
    DetectionRule(r"logement meuble|location meublee|inventaire du mobilier", "BAIL_MEUBLE", 6),
    DetectionRule(r"logement vide|location vide|logement nu\b", "BAIL_VIDE", 6),
)
EXCLUDED: tuple[str, ...] = ()

# --- Mock reader -------------------------------------------------------------------------------

# field -> labels of the two layouts (``tableau``, then ``formulaire``).
LABELS: dict[str, list[str]] = {
    "bail_bailleur": ["Nom du bailleur", "Bailleur"],
    "bail_identifiant": ["Identifiant du bailleur", "Réf. bailleur"],
    "bail_bailleur_adresse": ["Adresse du bailleur", "Domicile du bailleur"],
    "bail_locataires": ["Locataires", "Preneur(s)"],
    "bail_adresse": ["Adresse du logement", "Situation du logement"],
    "bail_code_postal": ["Code postal du logement", "CP du logement"],
    "bail_ville": ["Commune du logement", "Localité du logement"],
    "bail_type": ["Type de logement", "Nature du logement"],
    "bail_surface": ["Surface du logement", "Surface louée"],
    "bail_pieces": ["Nombre de pièces principales", "Pièces principales"],
    "bail_lot": ["Lot de copropriété", "Lot n°"],
    "bail_signature": ["Date de signature", "Signé le"],
    "bail_effet": ["Date de prise d'effet", "Prise d'effet le"],
    "bail_duree": ["Durée du bail", "Durée de la location"],
    "bail_loyer": ["Loyer hors charges", "Loyer HC"],
    "bail_charges": ["Montant des charges", "Charges récupérables"],
    "bail_modalite": ["Modalité des charges", "Régime des charges"],
    "bail_depot": ["Dépôt de garantie", "Garantie versée"],
    "bail_indice": ["Indice de référence", "Révision selon"],
}

# Output field (last segment of its path) -> key of LABELS, for localisation. The landlord's
# address shares « adresse » with the dwelling: the dwelling (the subject of the lease) wins.
FIELD_LABELS: dict[str, str] = {
    "nom": "bail_bailleur",
    "identifiant": "bail_identifiant",
    "adresse": "bail_adresse",
    "code_postal": "bail_code_postal",
    "ville": "bail_ville",
    "type": "bail_type",
    "surface": "bail_surface",
    "nb_pieces": "bail_pieces",
    "lot": "bail_lot",
    "date_signature": "bail_signature",
    "date_effet": "bail_effet",
    "duree": "bail_duree",
    "loyer_hc": "bail_loyer",
    "charges": "bail_charges",
    "modalite_charges": "bail_modalite",
    "depot_garantie": "bail_depot",
    "indice_reference": "bail_indice",
}

WRITTEN_FORMS: dict[str, list[str]] = {
    "PROVISION": ["Provision sur charges", "provision"],
    "FORFAIT": ["Forfait de charges", "forfait"],
}

NUMBER = r"\d{1,3}(?:[ \u00a0\u202f]\d{3})+(?:[.,]\d{1,2})?|\d+(?:[.,]\d{1,2})?"
AMOUNT_RE = re.compile(
    r"(?P<num>" + NUMBER + r")\s*"
    r"(?P<unit>(?:€|eur(?:os?)?)(?:\s?/\s?(?:mois|an))?)?(?![\w])",
    re.IGNORECASE,
)
DURATION_RE = re.compile(r"(?P<num>\d+(?:[.,]\d+)?)\s*(?P<unit>ans?|ann[ée]es?|mois)\b", re.I)
SURFACE_RE = re.compile(r"(?P<num>\d+(?:[.,]\d+)?)\s*(?P<unit>m²|m2)", re.IGNORECASE)
REQUIRED_ALERTS = (
    "bailleur.nom",
    "bailleur.identifiant",
    "locataires",
    "logement.adresse",
    "date_effet",
    "duree",
    "loyer_hc",
)


def _number(raw: str) -> float:
    return float(re.sub(r"[ \u00a0\u202f]", "", raw).replace(",", "."))


def parse_amount(raw: str | None) -> dict[str, Any] | None:
    """« 7 800,00 €/an » -> {"valeur": 7800.0, "unite": "€/an"}; ``None`` when no number.
    The unit is kept as written (spaces around the slash removed)."""
    if not raw:
        return None
    m = AMOUNT_RE.search(raw)
    if not m:
        return None
    unit = re.sub(r"\s", "", m.group("unit")) if m.group("unit") else None
    return {"valeur": _number(m.group("num")), "unite": unit}


def parse_duration(raw: str | None) -> dict[str, Any] | None:
    """« 3 ans » -> {"valeur": 3.0, "unite": "ans"}; a number without unit is not a term."""
    if not raw:
        return None
    m = DURATION_RE.search(raw)
    if not m:
        return None
    return {"valeur": _number(m.group("num")), "unite": m.group("unit").lower()}


def parse_surface(raw: str | None) -> dict[str, Any] | None:
    if not raw:
        return None
    m = SURFACE_RE.search(raw)
    if not m:
        return None
    return {"valeur": _number(m.group("num")), "unite": "m²"}


def parse_modalite(raw: str | None) -> str | None:
    """« Provision sur charges » -> PROVISION, « Forfait » -> FORFAIT; anything else None."""
    if not raw:
        return None
    folded = fold(raw)
    found = [code for code in ("PROVISION", "FORFAIT") if code.lower() in folded]
    return found[0] if len(found) == 1 else None


def _identifier(raw: str | None) -> str | None:
    if not raw:
        return None
    m = re.search(r"\d{9}", raw.replace(" ", ""))
    return m.group(0) if m else raw


def _postcode(raw: str | None) -> str | None:
    if not raw:
        return None
    m = re.search(r"\d{5}", raw)
    return m.group(0) if m else raw


def _pieces(raw: str | None) -> float | None:
    if not raw:
        return None
    m = re.search(r"\d+", raw)
    return float(m.group(0)) if m else None


def _tenants(raw: str | None) -> list[dict[str, Any]]:
    """Tenants are printed on one line, separated by « ; »."""
    if not raw:
        return []
    return [{"nom": name.strip()} for name in raw.split(";") if name.strip()]


def read_mock(texte: str, type_code: str, ocr: bool) -> dict[str, Any]:
    """Mock reading of a lease (``ocr``: the text comes from OCR)."""
    doc = Document(texte, LABELS)
    alertes: list[str] = []
    modalite_ecrite = doc.get("bail_modalite")
    modalite = parse_modalite(modalite_ecrite)
    if modalite_ecrite and modalite is None:
        alertes.append(f"modalité des charges illisible : « {modalite_ecrite} »")
    payload: dict[str, Any] = {
        "type_diagnostic": type_code,
        "bailleur": {
            "nom": doc.get("bail_bailleur"),
            "identifiant": _identifier(doc.get("bail_identifiant")),
            "adresse": doc.get("bail_bailleur_adresse"),
        },
        "locataires": _tenants(doc.get("bail_locataires")),
        "logement": {
            "adresse": doc.get("bail_adresse"),
            "code_postal": _postcode(doc.get("bail_code_postal")),
            "ville": doc.get("bail_ville"),
            "type": doc.get("bail_type"),
            "surface": parse_surface(doc.get("bail_surface")),
            "nb_pieces": _pieces(doc.get("bail_pieces")),
            "lot": doc.get("bail_lot"),
        },
        "date_signature": parse_date(doc.get("bail_signature")),
        "date_effet": parse_date(doc.get("bail_effet")),
        "duree": parse_duration(doc.get("bail_duree")),
        # Read on the whole line: the value Document keeps may drop a trailing unit.
        "loyer_hc": parse_amount(doc.source_line.get("bail_loyer")),
        "charges": parse_amount(doc.source_line.get("bail_charges")),
        "modalite_charges": modalite,
        "depot_garantie": parse_amount(doc.source_line.get("bail_depot")),
        "indice_reference": doc.get("bail_indice"),
    }
    for path in REQUIRED_ALERTS:
        head, _, tail = path.partition(".")
        value = payload[head][tail] if tail else payload[head]
        if not value:
            alertes.append(f"champ attendu introuvable : {path}")
    payload["extrait_justificatif"] = doc.source_line.get("bail_loyer") or (
        doc.lines[0] if doc.lines else ""
    )
    payload["alertes"] = alertes
    return payload


# Double reading (#217): the rent, the deposit and the term, read twice when it is on.
CRITICAL_FIELDS: tuple[str, ...] = ("loyer_hc", "depot_garantie", "duree")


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
    audited_levels=(),
    vocabulary_fields=frozenset({"modalite_charges"}),
    critical_fields=CRITICAL_FIELDS,
)
