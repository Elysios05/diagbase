"""The roadworthiness test domain follows the contract (docs/domaines.md §2, §3.2)."""

from __future__ import annotations

import importlib
import subprocess
import sys
from datetime import date

import pytest
from pydantic import ValidationError

from diagbase.domaines import DOMAINES, all_types, domain_of_type, get_domain
from diagbase.domaines.controle_technique import DOMAIN
from diagbase.domaines.controle_technique.demo.generator import (
    CENTRES,
    MARQUES,
    fictitious_plate,
    fictitious_vin,
)
from diagbase.domaines.controle_technique.types import (
    LOCALISATIONS,
    NOMENCLATURE,
    VIN_ALPHABET,
    date_validite,
    gravite_max,
    vin_key,
)
from diagbase.extraction.champs import COMMON_FIELDS, StructureError
from diagbase.extraction.prompts import build_messages
from diagbase.extraction.schemas import json_schema_for
from diagbase.normalisation import normalize_key
from diagbase.unites import all_units, to_canonical
from tests.domaines.controle_technique.aides import extraction, payload

MODULES = [
    "diagbase.domaines.controle_technique",
    "diagbase.domaines.controle_technique.types",
    "diagbase.domaines.controle_technique.schemas",
    "diagbase.domaines.controle_technique.modeles",
    "diagbase.domaines.controle_technique.vue",
    "diagbase.domaines.controle_technique.reference",
    "diagbase.domaines.controle_technique.extraction",
    "diagbase.domaines.controle_technique.controle",
    "diagbase.domaines.controle_technique.versement",
    "diagbase.domaines.controle_technique.questions",
    "diagbase.domaines.controle_technique.colonnes",
    "diagbase.domaines.controle_technique.benchmark",
    "diagbase.domaines.controle_technique.demo",
    "diagbase.domaines.controle_technique.demo.generator",
    "diagbase.domaines.controle_technique.demo.layouts",
]


def test_le_domaine_est_enregistre_apres_les_autres():
    assert list(DOMAINES)[:2] == ["immobilier", "factures"]
    assert list(DOMAINES)[-1] == "controle_technique"
    assert get_domain("controle_technique") is DOMAIN
    assert domain_of_type("CT_PERIODIQUE") is DOMAIN
    assert domain_of_type("CT_CONTRE_VISITE") is DOMAIN
    assert {"CT_PERIODIQUE", "CT_CONTRE_VISITE"} <= set(all_types())


def test_types_composites_et_champs_obligatoires():
    by_code = {t.code: t for t in DOMAIN.types}
    assert all(t.archetype.value == "composite" for t in DOMAIN.types)
    assert all(t.champ_date == "date_controle" and t.unite_canonique == "km" for t in DOMAIN.types)
    assert "controle_initial" in by_code["CT_CONTRE_VISITE"].champs_obligatoires
    assert "controle_initial" not in by_code["CT_PERIODIQUE"].champs_obligatoires
    assert "resultat.verdict" in by_code["CT_PERIODIQUE"].champs_obligatoires
    assert DOMAIN.lists["defaillances"].key == "code"
    assert DOMAIN.lists["defaillances"].verdict == "gravite"
    assert DOMAIN.verdicts == ("verdict",)
    for t in DOMAIN.types:
        assert t.validite is not None and len(t.validite.description) <= 200  # column size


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


def test_schema_vocabulaires_et_valeurs_telles_qu_ecrites():
    ex = extraction(date_controle="02/03/2026")
    assert ex.date_controle == date(2026, 3, 2)
    with pytest.raises(StructureError):
        extraction(resultat={"verdict": "REFUSE", "defaillances": []})
    with pytest.raises(StructureError):
        extraction(
            resultat={"verdict": "FAVORABLE", "defaillances": [{"code": "D01", "gravite": "GRAVE"}]}
        )
    ex = extraction(resultat={"verdict": "AUTRE: illisible", "defaillances": []})
    assert ex.resultat.verdict == "AUTRE: illisible"


def test_schema_refuse_un_champ_inconnu_et_un_autre_type():
    with pytest.raises(StructureError):
        extraction(inconnu="x")
    with pytest.raises(ValidationError):
        all_types()["CT_PERIODIQUE"].schema.model_validate(payload("CT_CONTRE_VISITE"))


def test_message_envoye_a_l_ia():
    system, user = build_messages("CONTRE-VISITE\nRésultat Favorable", "CT_CONTRE_VISITE")
    assert system["content"].startswith(DOMAIN.extraction.intro)
    assert "même s'il ne correspond pas aux défaillances" in user["content"]
    assert "Contre-visite de contrôle technique" in user["content"]


def test_unites_sans_conflit_avec_les_autres_domaines():
    assert "distance" in all_units()
    assert to_canonical(100, "mi", "distance") == (160.9344, "km")
    assert to_canonical(84512, "km", "distance") == (84512, "km")


def test_regle_de_validite_ecrite_jamais_devinee():
    d = date(2026, 3, 2)
    assert date_validite("CT_PERIODIQUE", "FAVORABLE", d, None) == date(2028, 3, 2)
    assert date_validite("CT_PERIODIQUE", "DEFAVORABLE_MAJEURE", d, None) == date(2026, 5, 2)
    assert date_validite("CT_PERIODIQUE", "DEFAVORABLE_CRITIQUE", d, None) == d
    initial = date(2026, 1, 15)
    assert date_validite("CT_CONTRE_VISITE", "FAVORABLE", d, initial) == date(2028, 1, 15)
    # Unknown: no verdict, an unreadable one, no date, a re-test without its initial date.
    assert date_validite("CT_PERIODIQUE", None, d, None) is None
    assert date_validite("CT_PERIODIQUE", "AUTRE: illisible", d, None) is None
    assert date_validite("CT_PERIODIQUE", "FAVORABLE", None, None) is None
    assert date_validite("CT_CONTRE_VISITE", "FAVORABLE", d, None) is None


def test_cle_du_vin_detecte_tout_caractere_mal_lu():
    vin = "ZQ3FPCV3DLA0MGK18"
    assert vin_key(vin) == vin[8]
    for i in range(17):
        if i == 8:
            continue
        for c in VIN_ALPHABET:
            if c != vin[i]:
                misread = vin[:i] + c + vin[i + 1 :]
                assert vin_key(misread) != misread[8], misread
    assert vin_key("ZQ3") is None and vin_key("ZO3FPCV3DLA0MGK18") is None


def test_gravite_la_plus_grave():
    assert gravite_max([]) is None
    assert gravite_max(["MINEURE", "CRITIQUE", "MAJEURE"]) == "CRITIQUE"
    assert gravite_max(["MINEURE", None]) == "MINEURE"


def test_nomenclature_ecrite_par_nous_et_localisations_separables():
    assert all(len(code) == 3 and code[0] == "D" for code in NOMENCLATURE)
    # No wording ends with a whole location: a row read without its cells splits right.
    for libelle in NOMENCLATURE.values():
        for loc in LOCALISATIONS:
            assert not f" {normalize_key(libelle)}".endswith(f" {normalize_key(loc)}"), libelle


def test_identifiants_fictifs_jamais_reels():
    import random

    rng = random.Random(1)
    for _ in range(200):
        plate = fictitious_plate(rng)
        letters = plate[:2] + plate[-2:]
        assert set(letters) & set("IOU"), plate
        vin = fictitious_vin(rng)
        assert len(vin) == 17 and "Q" in vin and not set(vin) & set("IO")
        assert vin_key(vin) == vin[8]
    for c in CENTRES:
        assert c.numero_agrement.startswith("Z")
    # Brands invented for the demo, nothing else.
    assert {m[0] for m in MARQUES} == {"Aurévia", "Méridane", "Talvora", "Norvane", "Brisca"}


def test_alias_de_la_demonstration():
    brisemarre = CENTRES[0]
    assert brisemarre.raison_sociale == "Contrôle Auto du Brisemarre"
    assert set(brisemarre.noms_ecrits) >= {"CTA BRISEMARRE", "Ctrl. Auto Brisemarre"}
    assert "centre.raison_sociale" in DOMAIN.quality.alias_fields
