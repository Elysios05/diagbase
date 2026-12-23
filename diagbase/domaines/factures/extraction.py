"""Extraction: prompt wording, type detection and mock reader of the supplier invoices.

The mock reader (``read_mock``, used by the ``mock`` provider, no network) reads the
« label value » lines with the generic :class:`~diagbase.extraction.lecture_mock.Document`
and the lines of the invoice by pattern: the text layer does not split an invoice grid into
« | » cells (its header words are not grid headers for :mod:`diagbase.extraction.pdftext`), so
a row is « CODE designation quantity unit-price rate % amount », codes being one letter and two
digits (« L01 », OCR-tolerant through ``normalize_code``).

Absolute rule: nothing is invented. A value the reader cannot read is ``null`` with an alert;
a total is copied as printed, never recomputed from the lines; a line seen but not read keeps
its code and nothing else, with an alert, so that the sum check cannot pass by accident.
"""

from __future__ import annotations

import re
from typing import Any

from diagbase.extraction.domaine import DetectionRule, ExtractionSpec
from diagbase.extraction.lecture_mock import Document, normalize_code, parse_date

INTRO = "Tu extrais des données de factures et d'avoirs de fournisseurs français."
DEDUCTION_EXAMPLES = (
    "pas de total calculé à partir des lignes ; pas de taux de TVA ou d'échéance devinés"
)
VERDICT_EXAMPLES = "montant, taux de TVA, numéro de facture"

_COMMUNES = (
    "Recopie le fournisseur (raison sociale telle qu'imprimée, identifiant, n° de TVA "
    "intracommunautaire, adresse, code postal, ville), le client, le numéro, la date et "
    "l'échéance, la devise, chaque ligne (code, désignation, quantité, prix unitaire, taux de "
    "TVA en pourcentage, montant HT) et les totaux HT, TVA et TTC avec leur unité telle "
    "qu'écrite (€, EUR, k€). Ne recalcule jamais un total : s'il ne correspond pas à la somme "
    "des lignes, recopie-le tel quel et signale l'écart dans alertes."
)
INSTRUCTIONS: dict[str, str] = {
    "FACTURE": f"Facture fournisseur. {_COMMUNES} facture_origine vaut null.",
    "AVOIR": (
        f"Avoir fournisseur. {_COMMUNES} Les montants d'un avoir sont recopiés avec leur signe "
        "moins tel qu'imprimé ; facture_origine = numéro de la facture annulée, tel qu'écrit."
    ),
}

# The title is the type alone on its line (« FACTURE », « AVOIR »): a diagnostic or a lease
# that mentions invoices never has such a line.
RULES: tuple[DetectionRule, ...] = (
    DetectionRule(r"(?m)^\W*avoir\W*$", "AVOIR", 12),
    DetectionRule(r"facture d.origine|annule la facture|net a deduire", "AVOIR", 4),
    DetectionRule(r"(?m)^\W*facture\W*$", "FACTURE", 10),
    DetectionRule(r"net a payer|total ttc", "FACTURE", 3),
)
EXCLUDED: tuple[str, ...] = ()

# --- Mock reader -------------------------------------------------------------------------------

# field -> labels of the two layouts (longest first is enforced by Document). Keys carry the
# ``fac_`` prefix: the reading views shared by all domains never mix them with another domain's.
LABELS: dict[str, list[str]] = {
    "fac_fournisseur": ["Fournisseur", "Émetteur"],
    "fac_identifiant": ["Identifiant fournisseur", "Réf. entreprise"],
    "fac_tva": ["N° TVA intracommunautaire", "TVA intracom."],
    "fac_adresse": ["Adresse fournisseur", "Siège"],
    "fac_code_postal": ["Code postal", "CP"],
    "fac_ville": ["Ville", "Localité"],
    "fac_client": ["Client", "Destinataire"],
    "fac_client_adresse": ["Adresse de facturation", "Adresse du destinataire"],
    "fac_numero": ["N° de facture", "N° d'avoir", "Facture n°", "Avoir n°"],
    "fac_date": ["Date de facture", "Date de l'avoir", "Émise le"],
    "fac_echeance": ["Date d'échéance", "À régler avant le"],
    "fac_devise": ["Devise", "Monnaie"],
    "fac_origine": ["Facture d'origine", "Annule la facture"],
    "fac_total_ht": ["Total HT", "Montant hors taxes"],
    "fac_total_tva": ["Total TVA", "Montant TVA"],
    "fac_total_ttc": ["Total TTC", "Net à payer", "Net à déduire"],
}

# Output field (last segment of its path) -> key of LABELS, for localisation.
FIELD_LABELS: dict[str, str] = {
    "raison_sociale": "fac_fournisseur",
    "identifiant": "fac_identifiant",
    "tva_intracom": "fac_tva",
    "adresse": "fac_adresse",
    "code_postal": "fac_code_postal",
    "ville": "fac_ville",
    "numero": "fac_numero",
    "date_facture": "fac_date",
    "date_echeance": "fac_echeance",
    "devise": "fac_devise",
    "facture_origine": "fac_origine",
    "total_ht": "fac_total_ht",
    "total_tva": "fac_total_tva",
    "total_ttc": "fac_total_ttc",
}

LINE_LETTERS = "L"
UNITS = r"k€|€|EUR|euros?"
AMOUNT_RE = re.compile(
    r"(?P<sign>[-−–]+\s?)?"
    r"(?P<num>\d{1,3}(?:[ \u00a0\u202f]\d{3})+(?:[.,]\d{1,2})?|\d+(?:[.,]\d{1,2})?)"
    r"\s*(?P<unit>" + UNITS + r")?(?![\w])",
    re.IGNORECASE,
)
ROW_RE = re.compile(
    r"^(?P<code>\S+)\s+(?P<designation>.+?)\s+(?P<quantite>\d+(?:[.,]\d+)?)\s+"
    r"(?P<pu>[-−–]*\s?\d+[.,]\d{2})\s*(?P<u1>" + UNITS + r")\s+"
    r"(?P<taux>\d+(?:[.,]\d+)?)\s*[%°]+\s+"
    r"(?P<mt>[-−–]*\s?\d+[.,]\d{2})\s*(?P<u2>" + UNITS + r")$",
    re.IGNORECASE,
)
# A token of OCR specks inside a row (« 1 . 38,00 »): dropped before matching.
SPECK_RE = re.compile(r"^[^\w%€−–-]+$")
REQUIRED_ALERTS = ("numero", "date_facture", "fournisseur.identifiant", "total_ttc")


def _number(raw: str) -> float:
    return float(re.sub(r"[ \u00a0\u202f]", "", raw).replace(",", ".").replace("−", "-"))


def parse_amount(raw: str | None) -> dict[str, Any] | None:
    """« -1 234,50 € » -> {"valeur": -1234.5, "unite": "€"}; ``None`` when no number."""
    if not raw:
        return None
    m = AMOUNT_RE.search(raw)
    if not m:
        return None
    value = _number(m.group("num"))
    if m.group("sign"):
        value = -value
    return {"valeur": value, "unite": m.group("unit")}


def _identifier(raw: str | None) -> str | None:
    if not raw:
        return None
    m = re.search(r"\d{9}", raw.replace(" ", ""))
    return m.group(0) if m else raw


def _vat_number(raw: str | None) -> str | None:
    if not raw:
        return None
    m = re.search(r"[A-Z]{2}[0-9A-Z]{2}\d{9}", raw.replace(" ", ""))
    return m.group(0) if m else raw


def _reference(raw: str | None) -> str | None:
    """A document number: the last token holding a digit (« ; ; IB-F2025-0008 »)."""
    if not raw:
        return None
    tokens = re.findall(r"[A-Za-z0-9][\w/.-]*\d[\w/.-]*", raw)
    return tokens[-1].strip(".") if tokens else raw


def _postcode(raw: str | None) -> str | None:
    if not raw:
        return None
    m = re.search(r"\d{5}", raw)
    return m.group(0) if m else raw


def _currency(raw: str | None) -> str | None:
    if not raw:
        return None
    m = re.search(r"\b[A-Z]{3}\b", raw)
    return m.group(0) if m else raw


def _row(line: str) -> tuple[str | None, dict[str, Any] | None] | None:
    """One line of the invoice: ``(code, line)`` when read; ``(code, None)`` when the line
    starts with a line code but cannot be read; ``None`` when it is not a line. A line read
    whose code is unreadable (OCR « Lot » for « L01 » or « L07 ») keeps a ``None`` code."""
    tokens = [t for t in line.replace("|", " ").split() if not SPECK_RE.match(t)]
    if not tokens:
        return None
    code = normalize_code(tokens[0], LINE_LETTERS)
    m = ROW_RE.match(" ".join(tokens))
    if m is None:
        return (code, None) if code is not None else None
    return code, {
        "code": code,
        "designation": re.sub(r"(?:\s+[^\w(]+)+$", "", m.group("designation")).strip(),
        "quantite": _number(m.group("quantite")),
        "prix_unitaire": parse_amount(f"{m.group('pu')} {m.group('u1')}"),
        "taux_tva": _number(m.group("taux")),
        "montant_ht": parse_amount(f"{m.group('mt')} {m.group('u2')}"),
    }


def _total(doc: Document, field: str) -> dict[str, Any] | None:
    """A total read on its whole line: the value Document keeps drops a trailing « € »."""
    line = doc.source_line.get(field)
    return parse_amount(line) if line else None


def read_lines(lines: list[str], alertes: list[str]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for line in lines:
        found = _row(line)
        if found is None:
            continue
        code, row = found
        if row is not None and code is None:
            alertes.append(f"code de ligne illisible : « {line.split()[0]} »")
        if row is None:
            alertes.append(f"ligne de facture illisible : lignes[{code}]")
            row = {
                "code": code,
                "designation": None,
                "quantite": None,
                "prix_unitaire": None,
                "taux_tva": None,
                "montant_ht": None,
            }
        out.append(row)
    return out


def read_mock(texte: str, type_code: str, ocr: bool) -> dict[str, Any]:
    """Mock reading of an invoice or a credit note (``ocr``: the text comes from OCR)."""
    doc = Document(texte, LABELS)
    alertes: list[str] = []
    payload: dict[str, Any] = {
        "type_diagnostic": type_code,
        "fournisseur": {
            "raison_sociale": doc.get("fac_fournisseur"),
            "identifiant": _identifier(doc.get("fac_identifiant")),
            "tva_intracom": _vat_number(doc.get("fac_tva")),
            "adresse": doc.get("fac_adresse"),
            "code_postal": _postcode(doc.get("fac_code_postal")),
            "ville": doc.get("fac_ville"),
        },
        "client": {
            "raison_sociale": doc.get("fac_client"),
            "adresse": doc.get("fac_client_adresse"),
        },
        "numero": _reference(doc.get("fac_numero")),
        "date_facture": parse_date(doc.get("fac_date")),
        "date_echeance": parse_date(doc.get("fac_echeance")),
        "devise": _currency(doc.get("fac_devise")),
        "facture_origine": _reference(doc.get("fac_origine")),
        "lignes": read_lines(doc.lines, alertes),
        "total_ht": _total(doc, "fac_total_ht"),
        "total_tva": _total(doc, "fac_total_tva"),
        "total_ttc": _total(doc, "fac_total_ttc"),
    }
    for path in REQUIRED_ALERTS:
        head, _, tail = path.partition(".")
        value = payload[head][tail] if tail else payload[head]
        if not value:
            alertes.append(f"champ attendu introuvable : {path}")
    payload["extrait_justificatif"] = doc.source_line.get("fac_total_ttc") or (
        doc.lines[0] if doc.lines else ""
    )
    payload["alertes"] = alertes
    return payload


# Double reading (#217): the totals and the due date, read twice when it is on.
CRITICAL_FIELDS: tuple[str, ...] = ("total_ht", "total_tva", "total_ttc", "date_echeance")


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
    written_forms={},
    critical_fields=CRITICAL_FIELDS,
)
