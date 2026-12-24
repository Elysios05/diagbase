"""Test helpers: extraction payloads, reference rows, fake extraction service."""

from __future__ import annotations

import copy
import json
from datetime import date
from typing import Any

from diagbase import models as m
from diagbase.extraction.service import ExtractionOutcome
from diagbase.normalisation import normalize_address


def dpe_payload(**over: Any) -> dict[str, Any]:
    p: dict[str, Any] = {
        "type_diagnostic": "DPE",
        "bien": {
            "adresse": "12 rue des Tilleuls",
            "code_postal": "99001",
            "ville": "Valbrune",
            "type_bien": "APPARTEMENT",
            "annee_construction": 1975,
            "surface": {"valeur": 64.0, "unite": "m²"},
            "lot": "12",
            "reference_cadastrale": "VB 0042",
        },
        "diagnostiqueur": {
            "raison_sociale": "Diagnostics Hirondelle",
            "nom_operateur": "Camille Test",
            "numero_certification": "CERT-HIR-001",
            "organisme_certificateur": "Institut Vega Certification",
        },
        "date_visite": "2024-03-12",
        "date_rapport": "2024-03-14",
        "synthese": "Logement classé D",
        "niveau_confiance": 0.95,
        "extrait_justificatif": "Classe énergie : D (230 kWh/m²/an)",
        "alertes": [],
        "resultat": {
            "classe_energie": "D",
            "classe_ges": "E",
            "consommation_energie": {"valeur": 230.0, "unite": "kWh/m²/an"},
            "emissions_ges": {"valeur": 55.0, "unite": "kgCO2/m²/an"},
        },
    }
    for key, value in over.items():
        cur = p
        parts = key.split("__")
        for part in parts[:-1]:
            cur = cur[part]
        cur[parts[-1]] = value
    return p


def elec_payload(anomalie: bool = True) -> dict[str, Any]:
    p = dpe_payload()
    p["type_diagnostic"] = "ELECTRICITE"
    p["resultat"] = {
        "points_controle": [
            {"code": "E01", "libelle": "Appareil de coupure", "resultat": "CONFORME"},
            {
                "code": "E02",
                "libelle": "Prise de terre",
                "resultat": "ANOMALIE" if anomalie else "CONFORME",
                "localisation": "Cuisine",
            },
        ]
    }
    return p


def add_reference(session: Any) -> None:
    session.add(
        m.RefBien(
            ref_bien="B001",
            adresse="12 rue des Tilleuls",
            adresse_normalisee=normalize_address("12 rue des Tilleuls", "99001"),
            code_postal="99001",
            ville="Valbrune",
            type_bien="APPARTEMENT",
            annee_construction=1975,
            surface=64.0,
            lot="12",
            reference_cadastrale="VB 0042",
        )
    )
    session.add(
        m.RefDiagnostiqueur(
            raison_sociale="Diagnostics Hirondelle",
            numero_certification="CERT-HIR-001",
            organisme_certificateur="Institut Vega Certification",
            certification_valide_jusqu_au=date(2030, 1, 1),
        )
    )
    session.commit()


class FakeExtraction:
    """Replaces ``run_extraction``: returns queued outputs keyed by file content."""

    def __init__(self) -> None:
        self.outputs: dict[str, list[Any]] = {}
        self.calls = 0

    def queue(self, marker: str, *outputs: Any) -> None:
        self.outputs[marker] = list(outputs)

    def __call__(
        self,
        path: Any,
        settings: Any,
        tentative: int = 0,
        type_force: str | None = None,
        domaine: str | None = None,
    ) -> ExtractionOutcome:
        self.calls += 1
        content = path.read_bytes().decode("latin-1")
        marker = content.split("marker=")[1].split("\n")[0]
        queue = self.outputs[marker]
        out = queue.pop(0) if len(queue) > 1 else queue[0]
        if isinstance(out, Exception):
            raise out
        raw = out if isinstance(out, str) else json.dumps(copy.deepcopy(out))
        return ExtractionOutcome(
            texte=f"texte du PDF {marker}\nClasse énergie : D (230 kWh/m²/an)",
            ocr_utilise=False,
            type_detecte="DPE",
            sortie_brute=raw,
            tokens_entree=1000,
            tokens_sortie=200,
            cout_estime=0.006,
        )


def pdf_bytes(marker: str) -> bytes:
    return f"%PDF-1.4\nmarker={marker}\n%%EOF\n".encode("latin-1")


def jeton_session(login: str) -> str:
    """Session token of ``login`` as the login route makes it (an unknown login is allowed)."""
    from sqlalchemy import select

    from diagbase.config import get_settings
    from diagbase.db import session_factory
    from diagbase.models import Utilisateur
    from diagbase.security import cle_session, sign_token, version_mdp

    settings = get_settings()
    with session_factory()() as s:
        compte = s.scalar(select(Utilisateur).where(Utilisateur.login == login))
    version = version_mdp(compte.mot_de_passe_hash) if compte else ""
    cle = cle_session(settings.secret_key, settings.data_dir)
    return sign_token({"sub": login, "v": version}, cle)
