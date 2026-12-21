"""Shared builders of the roadworthiness test tests: a consistent extraction, overridable field
by field."""

from __future__ import annotations

import copy
from typing import Any

from diagbase.domaines.controle_technique.demo.generator import CENTRES
from diagbase.domaines.controle_technique.schemas import ExtractionControleBase
from diagbase.extraction.schemas import parse_extraction

BRISEMARRE = CENTRES[0]
VIN = "ZQ3FPCV3LLA0MGK18"


def payload(type_code: str = "CT_PERIODIQUE", **over: Any) -> dict[str, Any]:
    p: dict[str, Any] = {
        "type_diagnostic": type_code,
        "niveau_confiance": 0.9,
        "extrait_justificatif": "Résultat du contrôle Défavorable (défaillances majeures)",
        "vehicule": {
            "immatriculation": "ZU-389-FJ",
            "vin": VIN,
            "marque": "Aurévia",
            "modele": "Lumen",
            "categorie": "M1",
            "energie": "Essence",
            "date_premiere_immatriculation": "2014-11-10",
            "kilometrage": {"valeur": 84512, "unite": "km"},
        },
        "centre": {
            "raison_sociale": BRISEMARRE.raison_sociale,
            "numero_agrement": BRISEMARRE.numero_agrement,
            "controleur": "Lucien Varenne",
            "numero_agrement_controleur": "Z56T0231",
            "adresse": BRISEMARRE.adresse,
            "ville": BRISEMARRE.ville,
        },
        "date_controle": "2026-03-02",
        "date_limite_contre_visite": "2026-05-02",
        "controle_initial": "2026-01-15" if type_code == "CT_CONTRE_VISITE" else None,
        "resultat": {
            "verdict": "DEFAVORABLE_MAJEURE",
            "defaillances": [
                {
                    "code": "D02",
                    "libelle": "Feu stop inopérant",
                    "gravite": "MAJEURE",
                    "localisation": "Arrière gauche",
                },
                {
                    "code": "D09",
                    "libelle": "Essuie-glace inefficace",
                    "gravite": "MINEURE",
                    "localisation": None,
                },
            ],
        },
    }
    for key, value in over.items():
        p[key] = value
    return copy.deepcopy(p)


def favorable(type_code: str = "CT_PERIODIQUE", **over: Any) -> dict[str, Any]:
    """A favourable test: only a minor defect, no re-test date."""
    p = payload(type_code, date_limite_contre_visite=None, **over)
    if "resultat" not in over:
        p["resultat"] = {"verdict": "FAVORABLE", "defaillances": p["resultat"]["defaillances"][1:]}
    return p


def extraction(type_code: str = "CT_PERIODIQUE", **over: Any) -> ExtractionControleBase:
    ex = parse_extraction(payload(type_code, **over))
    assert isinstance(ex, ExtractionControleBase)
    return ex


def as_extraction(p: dict[str, Any]) -> ExtractionControleBase:
    ex = parse_extraction(copy.deepcopy(p))
    assert isinstance(ex, ExtractionControleBase)
    return ex


def with_vehicle(**fields: Any) -> dict[str, Any]:
    v = payload()["vehicule"]
    v.update(fields)
    return v


def with_centre(**fields: Any) -> dict[str, Any]:
    c = payload()["centre"]
    c.update(fields)
    return c
