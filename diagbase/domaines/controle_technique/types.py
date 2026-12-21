"""Données: document types, vocabularies, defect nomenclature and validity rule of the vehicle
roadworthiness tests (docs/domaines.md §3.2, P2-2).

Two types, both composite: CT_PERIODIQUE (a periodic test) and CT_CONTRE_VISITE (the re-test
after an unfavourable result). The written verdict and the defects live under ``resultat``
(``resultat.verdict``, ``resultat.defaillances``), like every verdict and list of the core.

The defect nomenclature below is **simplified and written by us**: short codes ``D01``…, one
letter and two digits, with our own wording. It is not an official list.

Validity is computed when the test is filed, from the written verdict, by the rule written in
:func:`date_validite`; it is never guessed: an unknown verdict, or a re-test whose initial
test date is not printed, has no validity date.
"""

from __future__ import annotations

from datetime import date

from diagbase.domaines.contrat import DocumentType, ListSpec
from diagbase.domaines.controle_technique.schemas import (
    ExtractionContreVisite,
    ExtractionCTPeriodique,
)
from diagbase.referentiel import Archetype, ValidityRule, add_months

CT_PERIODIQUE = "CT_PERIODIQUE"
CT_CONTRE_VISITE = "CT_CONTRE_VISITE"

CHAMP_DATE = "date_controle"
UNITE_KM = "km"

FAVORABLE = "FAVORABLE"
DEFAVORABLE_MAJEURE = "DEFAVORABLE_MAJEURE"
DEFAVORABLE_CRITIQUE = "DEFAVORABLE_CRITIQUE"
VERDICTS_ECRITS: tuple[str, ...] = (FAVORABLE, DEFAVORABLE_MAJEURE, DEFAVORABLE_CRITIQUE)

MINEURE, MAJEURE, CRITIQUE = "MINEURE", "MAJEURE", "CRITIQUE"
GRAVITES: tuple[str, ...] = (MINEURE, MAJEURE, CRITIQUE)

# Verdict that the most serious defect calls for (no defect, or only minor ones: favourable).
VERDICT_ATTENDU: dict[str | None, str] = {
    None: FAVORABLE,
    MINEURE: FAVORABLE,
    MAJEURE: DEFAVORABLE_MAJEURE,
    CRITIQUE: DEFAVORABLE_CRITIQUE,
}

# Simplified nomenclature, written by us: code -> wording.
NOMENCLATURE: dict[str, str] = {
    "D01": "Feu de croisement inopérant",
    "D02": "Feu stop inopérant",
    "D03": "Clignotant défectueux",
    "D04": "Pneumatique usé au-delà du témoin",
    "D05": "Disque de frein usé",
    "D06": "Efficacité du frein de service insuffisante",
    "D07": "Déséquilibre de freinage important",
    "D08": "Fuite d'huile moteur",
    "D09": "Essuie-glace inefficace",
    "D10": "Rétroviseur extérieur endommagé",
    "D11": "Plaque d'immatriculation illisible",
    "D12": "Corrosion perforante du longeron",
    "D13": "Jeu excessif dans la direction",
    "D14": "Ceinture de sécurité défectueuse",
    "D15": "Échappement non étanche",
    "D16": "Pare-brise fissuré dans le champ de vision",
    "D17": "Avertisseur sonore inopérant",
    "D18": "Rotule de suspension usée",
}

# Where a defect is located, as our documents write it (none ends a wording of the
# nomenclature, so a row read without its cells can still be split, see extraction.py).
LOCALISATIONS: tuple[str, ...] = (
    "Avant gauche",
    "Avant droit",
    "Arrière gauche",
    "Arrière droit",
    "Avant",
    "Arrière",
    "Habitacle",
    "Compartiment moteur",
    "Soubassement",
)

REQUIRED: tuple[str, ...] = (
    "vehicule.immatriculation",
    "vehicule.vin",
    "vehicule.kilometrage",
    "centre.raison_sociale",
    "centre.numero_agrement",
    "date_controle",
    "resultat.verdict",
)

MOIS_FAVORABLE = 24
MOIS_CONTRE_VISITE = 2

VALIDITE = ValidityRule(
    months=MOIS_FAVORABLE,
    months_if_positive=MOIS_CONTRE_VISITE,
    # At most 200 characters (types_diagnostic.regle_validite).
    description=(
        "Favorable : 24 mois (contre-visite : 24 mois après le contrôle initial) ; défavorable "
        "majeure : contre-visite sous 2 mois ; défavorable critique : jour du contrôle."
    ),
)

TYPES_DOCUMENT: tuple[DocumentType, ...] = (
    DocumentType(
        code=CT_PERIODIQUE,
        libelle="Contrôle technique périodique",
        libelle_court="CT",
        archetype=Archetype.COMPOSITE,
        schema=ExtractionCTPeriodique,
        champs_obligatoires=REQUIRED,
        champ_date=CHAMP_DATE,
        unite_canonique=UNITE_KM,
        validite=VALIDITE,
    ),
    DocumentType(
        code=CT_CONTRE_VISITE,
        libelle="Contre-visite de contrôle technique",
        libelle_court="Contre-visite",
        archetype=Archetype.COMPOSITE,
        schema=ExtractionContreVisite,
        champs_obligatoires=(*REQUIRED, "controle_initial"),
        champ_date=CHAMP_DATE,
        unite_canonique=UNITE_KM,
        validite=VALIDITE,
    ),
)

# The defects, paired by their printed code; their verdict is the gravity.
LISTS: dict[str, ListSpec] = {"defaillances": ListSpec(key="code", verdict="gravite")}

# Scalar verdict under ``resultat``: the written result of the test.
VERDICTS: tuple[str, ...] = ("verdict",)


# Check character of our fictitious VINs (our own rule, not a real one): the 9th character is
# VIN_ALPHABET[sum(weight * index of each other character) % 34]. The weights are odd and never
# 17, hence prime with 34: any single misread character changes the key.
VIN_ALPHABET = "0123456789ABCDEFGHJKLMNPQRSTUVWXYZ"  # no I, no O
VIN_WEIGHTS = (1, 3, 5, 7, 9, 11, 13, 15, 19, 21, 23, 25, 27, 29, 31, 33)
VIN_KEY_INDEX = 8


def vin_key(vin: str) -> str | None:
    """The check character our rule gives ``vin`` (17 characters), ``None`` if it cannot."""
    if len(vin) != 17 or any(c not in VIN_ALPHABET for c in vin):
        return None
    others = vin[:VIN_KEY_INDEX] + vin[VIN_KEY_INDEX + 1 :]
    total = sum(w * VIN_ALPHABET.index(c) for w, c in zip(VIN_WEIGHTS, others, strict=True))
    return VIN_ALPHABET[total % len(VIN_ALPHABET)]


def gravite_max(gravites: list[str | None]) -> str | None:
    """The most serious gravity of a list (``None`` when the list is empty)."""
    known = [g for g in gravites if g in GRAVITES]
    return max(known, key=GRAVITES.index) if known else None


def date_validite(
    type_code: str, verdict: str | None, date_controle: date | None, controle_initial: date | None
) -> date | None:
    """Validity date written by the rule (:data:`VALIDITE`); ``None`` when the document does
    not give what the rule needs (verdict, date, initial test date of a re-test)."""
    if date_controle is None or verdict not in VERDICTS_ECRITS:
        return None
    if verdict == DEFAVORABLE_CRITIQUE:
        return date_controle
    if verdict == DEFAVORABLE_MAJEURE:
        return add_months(date_controle, MOIS_CONTRE_VISITE)
    if type_code == CT_CONTRE_VISITE:
        return add_months(controle_initial, MOIS_FAVORABLE) if controle_initial else None
    return add_months(date_controle, MOIS_FAVORABLE)
