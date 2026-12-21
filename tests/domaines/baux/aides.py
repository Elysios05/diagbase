"""Shared builders of the lease tests: a consistent extraction, overridable field by field."""

from __future__ import annotations

import copy
from typing import Any

from diagbase.domaines.baux.demo.generator import BAILLEURS
from diagbase.domaines.baux.schemas import ExtractionBailBase
from diagbase.extraction.schemas import parse_extraction

TILLEULS = BAILLEURS[0]


def payload(type_code: str = "BAIL_VIDE", **over: Any) -> dict[str, Any]:
    meuble = type_code == "BAIL_MEUBLE"
    p: dict[str, Any] = {
        "type_diagnostic": type_code,
        "niveau_confiance": 0.9,
        "extrait_justificatif": "Loyer hors charges 650,00 €/mois",
        "bailleur": {
            "nom": TILLEULS.nom,
            "identifiant": TILLEULS.identifiant,
            "adresse": TILLEULS.adresse,
        },
        "locataires": [{"nom": "Mme Ondine Calvérac"}, {"nom": "M. Basile Morvaneau"}],
        "logement": {
            "adresse": "12 rue des Glycinettes",
            "code_postal": "71240",
            "ville": "Saint-Corvelin",
            "type": "Appartement",
            "surface": {"valeur": 50.0, "unite": "m²"},
            "nb_pieces": 2,
            "lot": "7",
        },
        "date_signature": "2026-02-10",
        "date_effet": "2026-03-01",
        "duree": {"valeur": 1, "unite": "an"} if meuble else {"valeur": 3, "unite": "ans"},
        "loyer_hc": {"valeur": 650.0, "unite": "€/mois"},
        "charges": {"valeur": 40.0, "unite": "€/mois"},
        "modalite_charges": "FORFAIT" if meuble else "PROVISION",
        "depot_garantie": {"valeur": 1300.0 if meuble else 650.0, "unite": "€"},
        "indice_reference": "IRL du 4e trimestre 2025",
    }
    for key, value in over.items():
        p[key] = value
    return copy.deepcopy(p)


def extraction(type_code: str = "BAIL_VIDE", **over: Any) -> ExtractionBailBase:
    ex = parse_extraction(payload(type_code, **over))
    assert isinstance(ex, ExtractionBailBase)
    return ex
