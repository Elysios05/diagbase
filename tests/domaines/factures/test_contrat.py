"""The invoice domain follows the contract (docs/domaines.md §2, §3.2)."""

from __future__ import annotations

import importlib
import subprocess
import sys

import pytest
from pydantic import ValidationError

from diagbase.domaines import DOMAINES, all_types, domain_of_type, get_domain
from diagbase.domaines.factures import DOMAIN
from diagbase.domaines.factures.demo.generator import (
    FOURNISSEURS,
    fictitious_siren,
    fictitious_vat,
    luhn_ok,
    vat_key,
)
from diagbase.extraction.champs import COMMON_FIELDS, StructureError
from diagbase.extraction.prompts import build_messages
from diagbase.extraction.schemas import json_schema_for
from diagbase.unites import all_units, to_canonical
from tests.domaines.factures.aides import extraction, payload

MODULES = [
    "diagbase.domaines.factures",
    "diagbase.domaines.factures.types",
    "diagbase.domaines.factures.schemas",
    "diagbase.domaines.factures.modeles",
    "diagbase.domaines.factures.vue",
    "diagbase.domaines.factures.reference",
    "diagbase.domaines.factures.extraction",
    "diagbase.domaines.factures.controle",
    "diagbase.domaines.factures.versement",
    "diagbase.domaines.factures.questions",
    "diagbase.domaines.factures.colonnes",
    "diagbase.domaines.factures.benchmark",
    "diagbase.domaines.factures.demo",
    "diagbase.domaines.factures.demo.generator",
    "diagbase.domaines.factures.demo.layouts",
]


def test_le_domaine_est_enregistre_apres_l_immobilier():
    assert list(DOMAINES)[:2] == ["immobilier", "factures"]
    assert get_domain("factures") is DOMAIN
    assert domain_of_type("FACTURE") is DOMAIN
    assert domain_of_type("AVOIR") is DOMAIN
    assert {"FACTURE", "AVOIR"} <= set(all_types())


def test_types_et_champs_obligatoires():
    by_code = {t.code: t for t in DOMAIN.types}
    assert by_code["FACTURE"].champ_date == "date_facture"
    assert "facture_origine" in by_code["AVOIR"].champs_obligatoires
    assert "facture_origine" not in by_code["FACTURE"].champs_obligatoires
    assert all(t.validite is None and t.unite_canonique == "€" for t in DOMAIN.types)
    assert DOMAIN.lists["lignes"].key == "code"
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


def test_schema_accepte_les_montants_tels_qu_ecrits():
    ex = extraction(
        "AVOIR", total_ttc={"valeur": "-1 234,50", "unite": "EUR"}, date_facture="02/03/2026"
    )
    assert ex.total_ttc is not None and ex.total_ttc.valeur == -1234.5
    assert ex.date_facture is not None and ex.date_facture.isoformat() == "2026-03-02"


def test_schema_refuse_un_champ_inconnu_et_un_autre_type():
    with pytest.raises(StructureError):
        extraction(inconnu="x")
    with pytest.raises(ValidationError):
        all_types()["FACTURE"].schema.model_validate(payload("AVOIR"))


def test_message_envoye_a_l_ia():
    system, user = build_messages("FACTURE\nTotal TTC 66,00 €", "AVOIR")
    assert system["content"].startswith(DOMAIN.extraction.intro)
    assert "Ne recalcule jamais un total" in user["content"]
    assert "signe" in user["content"] and "Avoir fournisseur" in user["content"]


def test_unites_sans_conflit_avec_l_immobilier():
    assert "montant" in all_units()
    assert to_canonical(1.2345, "k€", "montant") == (1234.5, "€")
    assert to_canonical(10, "EUR", "montant") == (10, "€")


def test_identifiants_fictifs_invalides_par_construction():
    for i in range(200):
        siren = fictitious_siren(i)
        assert len(siren) == 9 and siren.isdigit()
        assert not luhn_ok(siren)
        vat = fictitious_vat(siren)
        assert vat.startswith("FR") and vat.endswith(siren)
        assert int(vat[2:4]) != vat_key(siren)
    for f in FOURNISSEURS:
        assert not luhn_ok(f.identifiant)
    assert luhn_ok("732829320")  # the check itself recognises a valid number


def test_alias_de_la_demonstration():
    ventelune = FOURNISSEURS[0]
    assert ventelune.raison_sociale == "Papeterie Ventelune"
    assert set(ventelune.noms_ecrits) >= {"VENTELUNE PAPETERIE SARL", "Pap. Ventelune"}
    assert "fournisseur.raison_sociale" in DOMAIN.quality.alias_fields
