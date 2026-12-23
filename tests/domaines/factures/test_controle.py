"""Quality checks of the invoices, one by one: checked, never recomputed (docs/domaines.md §3.2)."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest
from sqlalchemy.orm import Session

from diagbase import models as m
from diagbase.domaines.factures import controle
from diagbase.domaines.factures.demo.generator import write_reference
from diagbase.domaines.factures.reference import load
from diagbase.domaines.factures.versement import commit_extraction
from diagbase.quality.aliases import upsert_alias
from diagbase.quality.domaine import Critere
from diagbase.quality.engine import evaluate
from tests.domaines.factures.aides import VENTELUNE, extraction

TODAY = date(2026, 12, 1)


def _consistency(**over: object) -> tuple[Critere, list[str]]:
    type_code = str(over.pop("type_code", "FACTURE"))
    crit = Critere("coherence_interne", "Cohérence", 25)
    bloquantes: list[str] = []
    controle.consistency(extraction(type_code, **over), crit, bloquantes, TODAY)
    return crit, bloquantes


def _failed(crit: Critere) -> set[str]:
    return {c.libelle for c in crit.checks if not c.ok}


def test_facture_coherente_sans_ecart():
    crit, bloquantes = _consistency()
    assert _failed(crit) == set() and bloquantes == []
    assert {c.libelle for c in crit.checks} >= {
        "somme des lignes = total HT",
        "total HT + TVA = total TTC",
        "taux de TVA connus",
        "échéance ≥ date de facture",
        "montants positifs (facture)",
    }


def test_somme_des_lignes_differente_du_ht_signalee_jamais_corrigee():
    ex_ht = {"valeur": 65.0, "unite": "€"}
    crit, bloquantes = _consistency(total_ht=ex_ht, total_ttc={"valeur": 76.0, "unite": "€"})
    assert _failed(crit) == {"somme des lignes = total HT"}
    assert any("somme des lignes" in b for b in bloquantes)
    # The extraction is left as printed.
    assert extraction(total_ht=ex_ht).total_ht.valeur == 65.0  # type: ignore[union-attr]


def test_ht_plus_tva_different_du_ttc():
    crit, bloquantes = _consistency(total_ttc={"valeur": 67.0, "unite": "€"})
    assert _failed(crit) == {"total HT + TVA = total TTC"}
    assert any("total TTC incohérent" in b for b in bloquantes)


def test_un_centime_d_arrondi_est_tolere_pas_plus():
    crit, _ = _consistency(total_ttc={"valeur": 66.01, "unite": "€"})
    assert _failed(crit) == set()
    crit, _ = _consistency(total_ttc={"valeur": 66.03, "unite": "€"})
    assert _failed(crit) == {"total HT + TVA = total TTC"}


def test_totaux_compares_en_euros_quelle_que_soit_l_unite():
    crit, _ = _consistency(total_ttc={"valeur": 0.066, "unite": "k€"})
    assert _failed(crit) == set()


def test_taux_de_tva_inconnu():
    p = extraction().model_dump(mode="json")
    p["lignes"][0]["taux_tva"] = 19.6
    crit, bloquantes = _consistency(lignes=p["lignes"])
    assert _failed(crit) == {"taux de TVA connus"}
    assert bloquantes == ["taux de TVA inconnu : 19.6 %"]
    assert next(c for c in crit.checks if not c.ok).detail == "19.6 %"


def test_echeance_avant_la_date():
    crit, bloquantes = _consistency(date_echeance="2026-02-01")
    assert _failed(crit) == {"échéance ≥ date de facture"}
    assert bloquantes == ["échéance antérieure à la date de facture"]


def test_date_dans_le_futur_bloquante():
    crit, bloquantes = _consistency(date_facture="2027-01-05", date_echeance="2027-02-05")
    assert "date de facture passée" in _failed(crit)
    assert "date de facture dans le futur" in bloquantes


def test_avoir_negatif_accepte_positif_bloque():
    crit, bloquantes = _consistency(type_code="AVOIR")
    assert _failed(crit) == set() and bloquantes == []
    crit, bloquantes = _consistency(
        type_code="AVOIR",
        total_ht={"valeur": 55.0, "unite": "€"},
        total_tva={"valeur": 11.0, "unite": "€"},
        total_ttc={"valeur": 66.0, "unite": "€"},
    )
    assert "montants négatifs (avoir)" in _failed(crit)
    assert "avoir avec un montant positif" in bloquantes


def test_facture_negative_bloquee():
    _, bloquantes = _consistency(
        total_ht={"valeur": -55.0, "unite": "€"},
        total_tva={"valeur": -11.0, "unite": "€"},
        total_ttc={"valeur": -66.0, "unite": "€"},
    )
    assert "facture avec un montant négatif" in bloquantes


def test_ligne_illisible_somme_non_verifiable():
    p = extraction().model_dump(mode="json")
    p["lignes"][1]["montant_ht"] = None
    crit, bloquantes = _consistency(lignes=p["lignes"])
    assert "montant de chaque ligne lu" in _failed(crit)
    assert any("ligne de facture illisible" in b for b in bloquantes)


def test_aucune_ligne():
    crit, _ = _consistency(lignes=[])
    assert "lignes de la facture lues" in _failed(crit)


def test_identite_absente_bloquante():
    ex = extraction(numero=None, date_facture=None, fournisseur={"raison_sociale": "X"})
    assert set(controle.blockers(ex)) == {
        "numéro de facture absent",
        "date de facture absente",
        "identifiant du fournisseur absent",
    }


def test_mesures_et_plausibilite():
    ex = extraction()
    paths = [p for p, _, kind in controle.measures(ex) if kind == "montant"]
    assert paths[:3] == ["total_ht", "total_tva", "total_ttc"]
    assert "lignes[1].montant_ht" in paths
    assert controle.plausibility(ex, TODAY)[0][2] == 66.0


def test_saisie_manuelle_d_un_montant():
    assert controle.saisie_montant("1 234,50") == {"valeur": 1234.5, "unite": "€"}
    with pytest.raises(ValueError, match="montant valide"):
        controle.saisie_montant("douze")


# --- With the engine: reference, aliases, duplicates ---------------------------------------


@pytest.fixture
def registre(session: Session, tmp_path: Path) -> Session:
    write_reference(tmp_path / "ref")
    assert load(session, tmp_path / "ref")["ref_fournisseurs"] >= 6
    session.commit()
    return session


def _rapport(session: Session, nom: str) -> m.Rapport:
    r = m.Rapport(
        fichier_source=nom,
        chemin_stockage=f"/tmp/{nom}",
        empreinte_sha256=nom.ljust(64, "0")[:64],
        depose_par="test",
        statut=m.Statut.COMMITTED.value,
    )
    session.add(r)
    session.flush()
    return r


def test_reference_vide_non_verifiee_non_bloquante(session: Session):
    # Issue #219: an empty registry is « non vérifié contre un registre », never blocking.
    ev = evaluate(session, extraction(), today=TODAY)
    assert not any("référence" in b for b in ev.erreurs_bloquantes)
    assert ev.non_verifie == ["fournisseur"]
    assert ev.to_dict()["non_verifie_registre"] == ["fournisseur"]


def test_facture_conforme_validee(registre: Session):
    ev = evaluate(registre, extraction(), today=TODAY)
    assert ev.erreurs_bloquantes == [] and ev.desaccords == []
    assert ev.valide


def test_variante_de_raison_sociale_arbitrage_puis_alias(registre: Session):
    fournisseur = extraction().fournisseur.model_dump()
    fournisseur["raison_sociale"] = "VENTELUNE PAPETERIE SARL"
    ev = evaluate(registre, extraction(fournisseur=fournisseur), today=TODAY)
    assert [d.champ for d in ev.desaccords] == ["fournisseur.raison_sociale"]
    assert any("raison sociale du fournisseur" in b for b in ev.erreurs_bloquantes)
    # The reviewer's answer is learnt: the next documents pass.
    upsert_alias(
        registre,
        "fournisseur.raison_sociale",
        "VENTELUNE PAPETERIE SARL",
        VENTELUNE.raison_sociale,
        "relecteur",
    )
    ev = evaluate(registre, extraction(fournisseur=fournisseur), today=TODAY)
    assert ev.desaccords == [] and ev.erreurs_bloquantes == []


def test_fournisseur_inconnu_de_la_reference(registre: Session):
    fournisseur = extraction().fournisseur.model_dump()
    fournisseur["identifiant"] = "000000001"
    ev = evaluate(registre, extraction(fournisseur=fournisseur), today=TODAY)
    check = next(
        c
        for crit in ev.criteres
        for c in crit.checks
        if c.libelle == "fournisseur présent dans la référence"
    )
    assert not check.ok


def test_meme_numero_meme_montant_est_un_reversement(registre: Session):
    commit_extraction(registre, _rapport(registre, "a.pdf"), extraction())
    ev = evaluate(registre, extraction(), today=TODAY)
    assert ev.erreurs_bloquantes == []


def test_meme_numero_autre_montant_bloquant(registre: Session):
    commit_extraction(registre, _rapport(registre, "a.pdf"), extraction())
    autre = extraction(
        total_ht={"valeur": 45.0, "unite": "€"},
        total_tva={"valeur": 9.0, "unite": "€"},
        total_ttc={"valeur": 54.0, "unite": "€"},
        lignes=extraction().model_dump(mode="json")["lignes"][:1],
    )
    ev = evaluate(registre, autre, today=TODAY)
    assert any(b.startswith("doublon : n° PV-F2026-0001") for b in ev.erreurs_bloquantes)
    # Another supplier may use the same number.
    fournisseur = autre.fournisseur.model_dump()
    fournisseur["identifiant"] = "000000001"
    ev = evaluate(registre, extraction(fournisseur=fournisseur), today=TODAY)
    assert not any(b.startswith("doublon") for b in ev.erreurs_bloquantes)
