"""Shared builders of the invoice tests: a consistent extraction, overridable field by field."""

from __future__ import annotations

import copy
from typing import Any

from diagbase.domaines.factures.demo.generator import FOURNISSEURS
from diagbase.domaines.factures.schemas import ExtractionFactureBase
from diagbase.extraction.schemas import parse_extraction

VENTELUNE = FOURNISSEURS[0]


def payload(type_code: str = "FACTURE", **over: Any) -> dict[str, Any]:
    sign = -1 if type_code == "AVOIR" else 1
    p: dict[str, Any] = {
        "type_diagnostic": type_code,
        "niveau_confiance": 0.9,
        "extrait_justificatif": "Total TTC 66,00 €",
        "fournisseur": {
            "raison_sociale": VENTELUNE.raison_sociale,
            "identifiant": VENTELUNE.identifiant,
            "tva_intracom": VENTELUNE.tva_intracom,
            "adresse": VENTELUNE.adresse,
            "code_postal": VENTELUNE.code_postal,
            "ville": VENTELUNE.ville,
        },
        "client": {"raison_sociale": "Atelier Grand-Cèdre", "adresse": "8 rue des Glycinettes"},
        "numero": "PV-F2026-0001",
        "date_facture": "2026-03-02",
        "date_echeance": "2026-04-01",
        "devise": "EUR",
        "facture_origine": "PV-F2026-0000" if type_code == "AVOIR" else None,
        "lignes": [
            {
                "code": "L01",
                "designation": "Ramettes papier A4 80 g",
                "quantite": 10,
                "prix_unitaire": {"valeur": sign * 4.5, "unite": "€"},
                "taux_tva": 20,
                "montant_ht": {"valeur": sign * 45.0, "unite": "€"},
            },
            {
                "code": "L02",
                "designation": "Classeurs à levier dos 8 cm",
                "quantite": 5,
                "prix_unitaire": {"valeur": sign * 2.0, "unite": "€"},
                "taux_tva": 20,
                "montant_ht": {"valeur": sign * 10.0, "unite": "€"},
            },
        ],
        "total_ht": {"valeur": sign * 55.0, "unite": "€"},
        "total_tva": {"valeur": sign * 11.0, "unite": "€"},
        "total_ttc": {"valeur": sign * 66.0, "unite": "€"},
    }
    for key, value in over.items():
        p[key] = value
    return copy.deepcopy(p)


def extraction(type_code: str = "FACTURE", **over: Any) -> ExtractionFactureBase:
    ex = parse_extraction(payload(type_code, **over))
    assert isinstance(ex, ExtractionFactureBase)
    return ex
