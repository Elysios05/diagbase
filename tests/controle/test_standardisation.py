"""Built-in standardisation rules (issue #40): same word, same value, never a judgement call."""

from __future__ import annotations

import pytest

from diagbase.domaines.immobilier.controle import ALIAS_FIELDS
from diagbase.normalisation import normalize_key, standardise_text
from diagbase.quality.aliases import AliasIndex, apply_aliases, upsert_alias


@pytest.mark.parametrize(
    ("variante", "attendu"),
    [
        ("St-Corvelin", "Saint-Corvelin"),
        ("St. Corvelin", "Saint Corvelin"),
        ("Ste-Orbelin-des-Prés", "Sainte-Orbelin-des-Prés"),
        ("Mont-St-Michel", "Mont-Saint-Michel"),
        ("  Saint-Corvelin  ", "Saint-Corvelin"),
        ("Saint-Corvelin", "Saint-Corvelin"),
    ],
)
def test_ville_saint_abrege(variante, attendu):
    assert standardise_text("bien.ville", variante) == attendu


def test_ville_ne_touche_pas_aux_mots_qui_contiennent_st():
    # "Stenay", "Pestel" contain "st" but are not the abbreviation.
    assert standardise_text("bien.ville", "Stenay") == "Stenay"
    assert standardise_text("bien.ville", "Pestel-la-Roche") == "Pestel-la-Roche"
    assert standardise_text("bien.ville", "Saint-Estève") == "Saint-Estève"


@pytest.mark.parametrize("variante", ["kb0298", "KB-0298", "kb 0298", "KB.0298", "KB 0298"])
def test_cadastre_forme_standard(variante):
    assert standardise_text("bien.reference_cadastrale", variante) == "KB 0298"


def test_cadastre_ne_confond_jamais_deux_parcelles():
    keys = {
        normalize_key(standardise_text("bien.reference_cadastrale", v))
        for v in ("KB 0298", "KB 0299", "KC 0298", "K 0298")
    }
    assert len(keys) == 4
    # Anything that is not a plain "section + number" is left untouched.
    assert standardise_text("bien.reference_cadastrale", "8 F KB 0298") == "8 F KB 0298"


def test_regles_limitees_aux_champs_prevus():
    assert standardise_text("diagnostiqueur.raison_sociale", "St Cabinet") == "St Cabinet"
    assert standardise_text("bien.adresse", "12 rue St-Jean") == "12 rue St-Jean"


def test_regle_integree_dans_les_alias(session):
    index = AliasIndex(session)
    assert index.canonical("bien.ville", "St-Corvelin") == "Saint-Corvelin"
    assert normalize_key(index.canonical("bien.ville", "St-Corvelin")) == normalize_key(
        index.canonical("bien.ville", "Saint-Corvelin")
    )
    payload = {"bien": {"ville": "Ste-Orbelin", "reference_cadastrale": "kb0298"}}
    out, applied = apply_aliases(session, payload)
    assert out["bien"] == {"ville": "Sainte-Orbelin", "reference_cadastrale": "KB 0298"}
    assert {a["champ"] for a in applied} == {"bien.ville", "bien.reference_cadastrale"}


def test_alias_appris_prime_apres_la_regle(session):
    upsert_alias(session, "bien.ville", "Saint-Corvelin", "Saint-Corvelin-les-Eaux", "u")
    index = AliasIndex(session)
    assert index.canonical("bien.ville", "St-Corvelin") == "Saint-Corvelin-les-Eaux"


def test_regles_n_ouvrent_pas_de_champ_alias():
    assert "bien.type_bien" not in ALIAS_FIELDS
