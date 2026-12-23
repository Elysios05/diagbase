"""Quality checks of the leases, one by one: a gap is reported, never corrected (§3.2)."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest
from sqlalchemy.orm import Session

from diagbase.domaines.baux import controle
from diagbase.domaines.baux.demo.generator import write_reference
from diagbase.domaines.baux.reference import is_loaded, load
from diagbase.quality.aliases import upsert_alias
from diagbase.quality.domaine import Critere
from diagbase.quality.engine import evaluate
from tests.domaines.baux.aides import TILLEULS, extraction

TODAY = date(2026, 12, 1)


def _consistency(**over: object) -> tuple[Critere, list[str]]:
    type_code = str(over.pop("type_code", "BAIL_VIDE"))
    crit = Critere("coherence_interne", "Cohérence", 25)
    bloquantes: list[str] = []
    controle.consistency(extraction(type_code, **over), crit, bloquantes, TODAY)
    return crit, bloquantes


def _failed(crit: Critere) -> set[str]:
    return {c.libelle for c in crit.checks if not c.ok}


@pytest.mark.parametrize("type_code", ["BAIL_VIDE", "BAIL_MEUBLE"])
def test_bail_conforme_sans_ecart(type_code: str):
    crit, bloquantes = _consistency(type_code=type_code)
    assert _failed(crit) == set() and bloquantes == []
    libelles = {c.libelle for c in crit.checks}
    assert {"date de signature passée", "prise d'effet ≥ signature"} <= libelles
    if type_code == "BAIL_VIDE":
        assert {
            "dépôt de garantie ≤ 1 mois de loyer (bail vide)",
            "durée ≥ 36 mois (bail vide)",
            "charges en provision (bail vide)",
        } <= libelles
    else:
        assert {
            "dépôt de garantie ≤ 2 mois de loyer (bail meublé)",
            "durée ≥ 12 mois (bail meublé)",
        } <= libelles
        assert "charges en provision (bail vide)" not in libelles  # a flat rate is allowed


def test_depot_au_dessus_du_plafond_signale_jamais_corrige():
    depot = {"valeur": 1300.0, "unite": "€"}
    crit, bloquantes = _consistency(depot_garantie=depot)
    assert _failed(crit) == {"dépôt de garantie ≤ 1 mois de loyer (bail vide)"}
    assert bloquantes == ["dépôt de garantie (1300,00 €) supérieur à 1 mois de loyer (650,00 €)"]
    assert extraction(depot_garantie=depot).depot_garantie.valeur == 1300.0  # type: ignore[union-attr]
    # Two months are allowed in a furnished lease, three are not.
    _, bloquantes = _consistency(type_code="BAIL_MEUBLE", depot_garantie=depot)
    assert bloquantes == []
    _, bloquantes = _consistency(
        type_code="BAIL_MEUBLE", depot_garantie={"valeur": 1950.0, "unite": "€"}
    )
    assert bloquantes and "2 mois" in bloquantes[0]


def test_plafond_du_depot_calcule_sur_le_loyer_mensuel():
    crit, bloquantes = _consistency(loyer_hc={"valeur": 7800.0, "unite": "€/an"})
    assert _failed(crit) == set() and bloquantes == []


@pytest.mark.parametrize(
    ("type_code", "duree", "minimum"),
    [
        ("BAIL_VIDE", {"valeur": 2, "unite": "ans"}, 36),
        ("BAIL_VIDE", {"valeur": 24, "unite": "mois"}, 36),
        ("BAIL_MEUBLE", {"valeur": 9, "unite": "mois"}, 12),
    ],
)
def test_duree_minimale(type_code: str, duree: dict[str, object], minimum: int):
    crit, bloquantes = _consistency(type_code=type_code, duree=duree)
    assert any(lib.startswith(f"durée ≥ {minimum} mois") for lib in _failed(crit))
    assert any("inférieure à" in b for b in bloquantes)


def test_duree_de_36_mois_ecrite_en_mois_acceptee():
    _, bloquantes = _consistency(duree={"valeur": 36, "unite": "mois"})
    assert bloquantes == []


def test_forfait_de_charges_en_bail_vide_signale():
    crit, bloquantes = _consistency(modalite_charges="FORFAIT")
    assert _failed(crit) == {"charges en provision (bail vide)"}
    assert bloquantes == ["forfait de charges dans un bail vide"]


def test_prise_d_effet_avant_la_signature():
    crit, bloquantes = _consistency(date_effet="2026-01-15")
    assert _failed(crit) == {"prise d'effet ≥ signature"}
    assert bloquantes == ["date de prise d'effet antérieure à la signature"]


def test_signature_dans_le_futur():
    crit, bloquantes = _consistency(date_signature="2027-01-05", date_effet="2027-02-01")
    assert "date de signature passée" in _failed(crit)
    assert "date de signature dans le futur" in bloquantes


def test_loyer_au_m2_non_plausible_va_en_revue():
    ex = extraction(loyer_hc={"valeur": 7800.0, "unite": "€/mois"})  # yearly amount
    label, champ, value, lo, hi = controle.plausibility(ex, TODAY)[0]
    assert (label, champ, value) == ("loyer au m² plausible", "loyer_hc", 156.0)
    assert not lo <= value <= hi  # type: ignore[operator]
    _, bloquantes = _consistency(loyer_hc={"valeur": 7800.0, "unite": "€/mois"})
    assert any(b.startswith("loyer au m² non plausible") for b in bloquantes)
    assert controle.plausibility(extraction(), TODAY)[0][2] == 13.0


def test_sans_surface_pas_de_loyer_au_m2():
    logement = extraction().logement.model_dump()
    logement["surface"] = None
    assert controle.plausibility(extraction(logement=logement), TODAY)[0][2] is None


def test_identite_absente_bloquante():
    ex = extraction(bailleur={"nom": "X"}, logement={}, date_effet=None)
    assert set(controle.blockers(ex)) == {
        "identifiant du bailleur absent",
        "adresse du logement absente",
        "date de prise d'effet absente",
    }


def test_mesures_et_saisie_manuelle():
    kinds = {p: kind for p, _, kind in controle.measures(extraction())}
    assert kinds == {
        "loyer_hc": "loyer_bail",
        "charges": "loyer_bail",
        "depot_garantie": "montant_bail",
        "duree": "duree_bail",
        "logement.surface": "surface_bail",
    }
    assert controle.saisie_loyer("1 234,50") == {"valeur": 1234.5, "unite": "€/mois"}
    assert controle.saisie_duree("36") == {"valeur": 36.0, "unite": "mois"}
    assert controle.saisie_montant({"valeur": 1, "unite": "€"}) == {"valeur": 1, "unite": "€"}
    with pytest.raises(ValueError, match="nombre valide"):
        controle.saisie_montant("douze")


@pytest.mark.parametrize(
    ("a", "b", "same"),
    [
        ("14 bd des Aubépines, 47310 Valbrune", TILLEULS.adresse, True),
        ("14, BOULEVARD DES AUBEPINES - 47310 VALBRUNE", TILLEULS.adresse, True),
        ("14 boulevard des Aubépines, bât. B, 47310 Valbrune", TILLEULS.adresse, True),
        ("16 boulevard des Aubépines, 47310 Valbrune", TILLEULS.adresse, False),
        ("2 rue des Carmilles, 47310 Valbrune", TILLEULS.adresse, False),
    ],
)
def test_adresse_appariee_par_normalisation_et_similarite(a: str, b: str, same: bool):
    assert controle.same_address(a, b) is same


# --- With the engine: reference, aliases ---------------------------------------------------


@pytest.fixture
def registre(session: Session, tmp_path: Path) -> Session:
    assert not is_loaded(session)
    write_reference(tmp_path / "ref")
    assert load(session, tmp_path / "ref")["ref_bailleurs"] == 5
    assert load(session, tmp_path / "absent") == {"ref_bailleurs": 0}
    assert is_loaded(session)
    session.commit()
    return session


def test_reference_vide_non_verifiee_non_bloquante(session: Session):
    # Issue #219: an empty registry is « non vérifié contre un registre », never blocking.
    ev = evaluate(session, extraction(), today=TODAY)
    assert not any("référence" in b for b in ev.erreurs_bloquantes)
    assert ev.non_verifie == ["bailleur"]
    assert ev.to_dict()["non_verifie_registre"] == ["bailleur"]


def test_bail_conforme_valide(registre: Session):
    ev = evaluate(registre, extraction(), today=TODAY)
    assert ev.erreurs_bloquantes == [] and ev.desaccords == []
    assert ev.valide


def test_variante_du_nom_de_sci_arbitrage_puis_alias(registre: Session):
    bailleur = extraction().bailleur.model_dump()
    bailleur["nom"] = "S.C.I. LES TILLEULS"
    ev = evaluate(registre, extraction(bailleur=bailleur), today=TODAY)
    assert [d.champ for d in ev.desaccords] == ["bailleur.nom"]
    assert any("nom du bailleur" in b for b in ev.erreurs_bloquantes)
    # The reviewer's answer is learnt: the next leases pass.
    upsert_alias(registre, "bailleur.nom", "S.C.I. LES TILLEULS", TILLEULS.nom, "relecteur")
    ev = evaluate(registre, extraction(bailleur=bailleur), today=TODAY)
    assert ev.desaccords == [] and ev.erreurs_bloquantes == []


def test_adresse_abregee_du_bailleur_sans_desaccord(registre: Session):
    bailleur = extraction().bailleur.model_dump()
    bailleur["adresse"] = "14 bd des Aubépines, 47310 Valbrune"
    ev = evaluate(registre, extraction(bailleur=bailleur), today=TODAY)
    assert ev.desaccords == []
    bailleur["adresse"] = "40 rue des Carmilles, 47310 Valbrune"
    ev = evaluate(registre, extraction(bailleur=bailleur), today=TODAY)
    assert [d.champ for d in ev.desaccords] == ["bailleur.adresse"]


def test_bailleur_inconnu_de_la_reference(registre: Session):
    bailleur = extraction().bailleur.model_dump()
    bailleur["identifiant"] = "000000001"
    ev = evaluate(registre, extraction(bailleur=bailleur), today=TODAY)
    check = next(
        c
        for crit in ev.criteres
        for c in crit.checks
        if c.libelle == "bailleur présent dans la référence"
    )
    assert not check.ok and "inconnu" in check.detail


def test_ecart_et_unite_inconnue_bloquants_avec_le_moteur(registre: Session):
    ev = evaluate(registre, extraction(modalite_charges="FORFAIT"), today=TODAY)
    assert "forfait de charges dans un bail vide" in ev.erreurs_bloquantes
    ev = evaluate(registre, extraction(loyer_hc={"valeur": 650, "unite": "€/semaine"}), today=TODAY)
    assert any("unité inconnue" in b for b in ev.erreurs_bloquantes)
