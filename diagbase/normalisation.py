"""Text normalisation helpers and identity keys (anti-duplicate)."""

from __future__ import annotations

import re
import unicodedata

_ABBREVIATIONS = {
    "av": "avenue",
    "ave": "avenue",
    "bd": "boulevard",
    "bld": "boulevard",
    "boul": "boulevard",
    "r": "rue",
    "pl": "place",
    "imp": "impasse",
    "che": "chemin",
    "ch": "chemin",
    "rte": "route",
    "all": "allee",
    "sq": "square",
    "fg": "faubourg",
    "st": "saint",
    "ste": "sainte",
    "bis": "bis",
}


def strip_accents(text: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c))


def normalize_key(text: str | None) -> str:
    """Case/accent/punctuation-insensitive key, used for alias lookups and matching."""
    if not text:
        return ""
    t = strip_accents(text).lower()
    t = re.sub(r"[^a-z0-9]+", " ", t)
    return " ".join(t.split())


def normalize_address(adresse: str | None, code_postal: str | None = None) -> str:
    """Normalised postal address: lower case, no accents, abbreviations expanded."""
    words = [_ABBREVIATIONS.get(w, w) for w in normalize_key(adresse).split()]
    norm = " ".join(words)
    if code_postal:
        norm = f"{norm} {normalize_key(code_postal)}".strip()
    return norm


_SAINT_RE = re.compile(r"\b(St|Ste)\b\.?", re.IGNORECASE)
_CADASTRE_RE = re.compile(r"^([A-Za-z]{1,2})[\s.\-/]*(\d{1,4})$")


def standardise_text(champ: str, value: str) -> str:
    """Deterministic, lossless rewriting of a text field into its standard spelling.

    Only rewrites that can never merge two really different values are allowed here:
    layout (spaces), and spellings that are the same word (``St`` is always ``Saint``).
    Anything that needs a judgement call stays an alias learnt from a human decision.
    """
    out = " ".join(value.split())
    if champ == "bien.ville":
        out = _SAINT_RE.sub(lambda m: "Sainte" if m.group(1).lower() == "ste" else "Saint", out)
    elif champ == "bien.reference_cadastrale":
        found = _CADASTRE_RE.match(out)
        if found:
            out = f"{found.group(1).upper()} {found.group(2)}"
    return out


# Placeholders written instead of a value: they must never enter an identity key.
SENTINELLES = {
    "",
    "nc",
    "n c",
    "na",
    "n a",
    "sans",
    "sans objet",
    "neant",
    "inconnu",
    "non communique",
    "non renseigne",
    "aucun",
    "x",
    "0",
}


def normalize_lot(lot: str | None) -> str:
    key = normalize_key(lot)
    key = re.sub(r"^(lot|n|no|numero)\s+", "", key)
    return "" if key in SENTINELLES else key


def is_sentinel(value: str | None) -> bool:
    return normalize_key(value) in SENTINELLES


def cle_identite_bien(adresse: str | None, code_postal: str | None, lot: str | None) -> str:
    """Identity key of a property: normalised address (+ postal code) + lot."""
    return f"{normalize_address(adresse, code_postal)}|{normalize_lot(lot)}"


def similarity(a: str | None, b: str | None) -> float:
    """Token-based similarity in [0, 1] (Dice coefficient on normalised words + bigrams)."""
    ka, kb = normalize_key(a), normalize_key(b)
    if not ka or not kb:
        return 0.0
    if ka == kb:
        return 1.0

    def grams(s: str) -> set[str]:
        s2 = f" {s} "
        return {s2[i : i + 2] for i in range(len(s2) - 1)}

    ga, gb = grams(ka), grams(kb)
    return 2 * len(ga & gb) / (len(ga) + len(gb))
