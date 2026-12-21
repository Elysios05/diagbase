"""The lease domain follows the contract (docs/domaines.md §2, §3.2)."""

from __future__ import annotations

import importlib
import subprocess
import sys

import pytest
from pydantic import ValidationError

from diagbase.domaines import DOMAINES, all_types, domain_of_type, get_domain
from diagbase.domaines.baux import DOMAIN
from diagbase.domaines.baux.demo.generator import BAILLEURS, fictitious_identifier, luhn_ok
from diagbase.extraction.champs import COMMON_FIELDS, StructureError
from diagbase.extraction.prompts import build_messages
from diagbase.extraction.schemas import json_schema_for
from diagbase.unites import all_units, to_canonical
from tests.domaines.baux.aides import extraction, payload

MODULES = [
    "diagbase.domaines.baux",
    "diagbase.domaines.baux.types",
    "diagbase.domaines.baux.schemas",
    "diagbase.domaines.baux.modeles",
    "diagbase.domaines.baux.vue",
    "diagbase.domaines.baux.reference",
    "diagbase.domaines.baux.extraction",
    "diagbase.domaines.baux.controle",
    "diagbase.domaines.baux.versement",
    "diagbase.domaines.baux.questions",
    "diagbase.domaines.baux.colonnes",
    "diagbase.domaines.baux.benchmark",
    "diagbase.domaines.baux.demo",
    "diagbase.domaines.baux.demo.generator",
    "diagbase.domaines.baux.demo.layouts",
]


def test_le_domaine_est_enregistre_apres_les_factures():
    assert list(DOMAINES)[:3] == ["immobilier", "factures", "baux"]  # #194 comes after
    assert get_domain("baux") is DOMAIN
    assert domain_of_type("BAIL_VIDE") is DOMAIN
    assert domain_of_type("BAIL_MEUBLE") is DOMAIN
    assert {"BAIL_VIDE", "BAIL_MEUBLE"} <= set(all_types())


def test_types_et_champs_obligatoires():
    by_code = {t.code: t for t in DOMAIN.types}
    assert set(by_code) == {"BAIL_VIDE", "BAIL_MEUBLE"}
    for t in DOMAIN.types:
        assert t.champ_date == "date_effet"
        assert t.validite is None and t.unite_canonique == "€/mois"
        assert {"bailleur.identifiant", "loyer_hc", "duree", "date_effet"} <= set(
            t.champs_obligatoires
        )
    assert DOMAIN.lists["locataires"].key == "nom"
    assert DOMAIN.verdicts == ()


@pytest.mark.parametrize("module", MODULES)
def test_chaque_module_s_importe_seul(module: str):
    out = subprocess.run(
        [sys.executable, "-c", f"import {module}"], capture_output=True, text=True, check=False
    )
    assert out.returncode == 0, out.stderr
    assert importlib.import_module(module)


def test_schema_communs_et_cle_de_type():
    for t in DOMAIN.types:
        assert set(COMMON_FIELDS) <= set(t.schema.model_fields)
        assert json_schema_for(t.code)["properties"]["type_diagnostic"]["default"] == t.code


def test_schema_accepte_les_valeurs_telles_qu_ecrites():
    ex = extraction(
        loyer_hc={"valeur": "7 800,00", "unite": "€/an"},
        duree={"valeur": "36", "unite": "mois"},
        date_effet="01/03/2026",
    )
    assert ex.loyer_hc is not None and ex.loyer_hc.valeur == 7800.0
    assert ex.loyer_hc.unite == "€/an"  # never converted by the schema
    assert ex.date_effet is not None and ex.date_effet.isoformat() == "2026-03-01"


def test_schema_refuse_un_champ_inconnu_une_modalite_inconnue_et_un_autre_type():
    with pytest.raises(StructureError):
        extraction(inconnu="x")
    with pytest.raises(StructureError):
        extraction(modalite_charges="MENSUEL")
    assert extraction(modalite_charges="AUTRE: au réel").modalite_charges == "AUTRE: au réel"
    with pytest.raises(ValidationError):
        all_types()["BAIL_VIDE"].schema.model_validate(payload("BAIL_MEUBLE"))


def test_message_envoye_a_l_ia():
    system, user = build_messages("CONTRAT DE LOCATION — LOGEMENT MEUBLÉ", "BAIL_MEUBLE")
    assert system["content"].startswith(DOMAIN.extraction.intro)
    assert "Ne convertis jamais un loyer annuel" in user["content"]
    assert "logement meublé" in user["content"]


def test_unites_sans_conflit_avec_les_autres_domaines():
    units = all_units()
    assert {"loyer_bail", "montant_bail", "duree_bail", "surface_bail"} <= set(units)
    assert to_canonical(7800, "€/an", "loyer_bail") == (650.0, "€/mois")
    assert to_canonical(650, "EUR/mois", "loyer_bail") == (650.0, "€/mois")
    assert to_canonical(3, "ans", "duree_bail") == (36.0, "mois")
    assert to_canonical(1, "an", "duree_bail") == (12.0, "mois")
    assert to_canonical(36, "mois", "duree_bail") == (36.0, "mois")
    assert to_canonical(48.5, "m²", "surface_bail") == (48.5, "m²")


def test_identifiants_fictifs_invalides_par_construction():
    for i in range(200):
        ident = fictitious_identifier(i)
        assert len(ident) == 9 and ident.isdigit()
        assert not luhn_ok(ident)
    for b in BAILLEURS:
        assert not luhn_ok(b.identifiant)
    assert luhn_ok("732829320")  # the check itself recognises a valid number


def test_alias_de_la_demonstration():
    tilleuls = BAILLEURS[0]
    assert tilleuls.nom == "SCI des Tilleuls"
    assert "S.C.I. LES TILLEULS" in tilleuls.noms_ecrits
    assert "bailleur.nom" in DOMAIN.quality.alias_fields
    assert sum(not b.en_reference for b in BAILLEURS) == 1
