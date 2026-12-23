"""Quality checks of the roadworthiness tests, one by one: reported, never corrected
(docs/domaines.md §3.2)."""

from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy.orm import Session

from diagbase import models as m
from diagbase.domaines.controle_technique import controle
from diagbase.domaines.controle_technique.demo.generator import write_reference
from diagbase.domaines.controle_technique.reference import load
from diagbase.domaines.controle_technique.versement import commit_extraction
from diagbase.quality.aliases import upsert_alias
from diagbase.quality.domaine import Critere
from diagbase.quality.engine import evaluate
from diagbase.quality.libelles import libelle_champ
from diagbase.quality.verdicts import verdicts_bloquants
from tests.domaines.controle_technique.aides import (
    BRISEMARRE,
    as_extraction,
    extraction,
    favorable,
    payload,
    with_centre,
    with_vehicle,
)

TODAY = date(2026, 12, 1)


def _consistency(p: dict[str, Any]) -> tuple[Critere, list[str]]:
    crit = Critere("coherence_interne", "Cohérence", 25)
    bloquantes: list[str] = []
    controle.consistency(as_extraction(p), crit, bloquantes, TODAY)
    return crit, bloquantes


def _failed(crit: Critere) -> set[str]:
    return {c.libelle for c in crit.checks if not c.ok}


def test_controle_coherent_sans_ecart():
    for p in (payload(), favorable(), payload("CT_CONTRE_VISITE")):
        crit, bloquantes = _consistency(p)
        assert _failed(crit) == set() and bloquantes == [], p["type_diagnostic"]
    crit, _ = _consistency(payload("CT_CONTRE_VISITE"))
    assert {c.libelle for c in crit.checks} >= {
        "date du contrôle passée",
        "première immatriculation ≤ date du contrôle",
        "date limite de contre-visite après le contrôle",
        "contrôle initial ≤ date de la contre-visite",
        "résultat cohérent avec la défaillance la plus grave",
        "codes de défaillance connus",
        "VIN au format (17 caractères, sans I ni O)",
        "clé de contrôle du VIN",
        "immatriculation au format AA-123-AA",
    }


@pytest.mark.parametrize(
    ("verdict", "gravites"),
    [
        ("FAVORABLE", ["MAJEURE"]),
        ("FAVORABLE", ["CRITIQUE", "MINEURE"]),
        ("DEFAVORABLE_MAJEURE", ["MINEURE"]),
        ("DEFAVORABLE_MAJEURE", []),
        ("DEFAVORABLE_MAJEURE", ["CRITIQUE"]),
        ("DEFAVORABLE_CRITIQUE", ["MAJEURE"]),
    ],
)
def test_resultat_incoherent_signale_jamais_corrige(verdict: str, gravites: list[str]):
    defects = [
        {"code": f"D0{i + 1}", "libelle": "x", "gravite": g, "localisation": None}
        for i, g in enumerate(gravites)
    ]
    p = payload(resultat={"verdict": verdict, "defaillances": defects})
    crit, bloquantes = _consistency(p)
    assert _failed(crit) == {"résultat cohérent avec la défaillance la plus grave"}
    assert any(b.startswith("résultat incohérent") for b in bloquantes)
    assert as_extraction(p).resultat.verdict == verdict  # left as written


@pytest.mark.parametrize(
    ("verdict", "gravites"),
    [
        ("FAVORABLE", []),
        ("FAVORABLE", ["MINEURE", "MINEURE"]),
        ("DEFAVORABLE_MAJEURE", ["MAJEURE", "MINEURE"]),
        ("DEFAVORABLE_CRITIQUE", ["CRITIQUE", "MAJEURE"]),
    ],
)
def test_resultat_coherent(verdict: str, gravites: list[str]):
    defects = [
        {"code": f"D0{i + 1}", "libelle": "x", "gravite": g, "localisation": None}
        for i, g in enumerate(gravites)
    ]
    _, bloquantes = _consistency(payload(resultat={"verdict": verdict, "defaillances": defects}))
    assert bloquantes == []


def test_gravite_illisible_resultat_non_verifiable():
    p = payload()
    p["resultat"]["defaillances"][0]["gravite"] = None
    crit, bloquantes = _consistency(p)
    assert _failed(crit) == {"gravité de chaque défaillance lue"}
    assert bloquantes == ["gravité d'une défaillance illisible : résultat non vérifiable"]


def test_premiere_immatriculation_apres_le_controle():
    crit, bloquantes = _consistency(
        payload(vehicule=with_vehicle(date_premiere_immatriculation="2026-06-01"))
    )
    assert _failed(crit) == {"première immatriculation ≤ date du contrôle"}
    assert bloquantes == ["première immatriculation postérieure au contrôle"]


def test_dates_incoherentes():
    _, bloquantes = _consistency(
        payload(date_controle="2027-01-05", date_limite_contre_visite=None)
    )
    assert "date du contrôle dans le futur" in bloquantes
    _, bloquantes = _consistency(payload(date_limite_contre_visite="2026-02-01"))
    assert bloquantes == ["date limite de contre-visite antérieure au contrôle"]
    _, bloquantes = _consistency(payload("CT_CONTRE_VISITE", controle_initial="2026-04-01"))
    assert bloquantes == ["contrôle initial postérieur à la contre-visite"]


def test_code_de_defaillance_hors_nomenclature():
    p = payload()
    p["resultat"]["defaillances"][1]["code"] = "D99"
    crit, bloquantes = _consistency(p)
    assert _failed(crit) == {"codes de défaillance connus"}
    assert bloquantes == ["code de défaillance inconnu : D99"]


@pytest.mark.parametrize(
    ("centre", "message"),
    [
        (with_centre(numero_agrement="Z56C14"), "n° d'agrément du centre invalide : Z56C14"),
        (
            with_centre(numero_agrement_controleur="Z56T023"),
            "n° d'agrément du contrôleur invalide : Z56T023",
        ),
    ],
)
def test_format_des_agrements(centre: dict[str, Any], message: str):
    _, bloquantes = _consistency(payload(centre=centre))
    assert bloquantes == [message]


@pytest.mark.parametrize(
    ("vehicule", "message"),
    [
        (with_vehicle(vin="ZOWKAH7TT7YW91JAH"), "VIN du véhicule mal formé : ZOWKAH7TT7YW91JAH"),
        (with_vehicle(vin="ZQ3FPCV"), "VIN du véhicule mal formé : ZQ3FPCV"),
        (
            with_vehicle(vin="ZQ3FPCV3DLA0MGK1B"),
            "clé de contrôle du VIN fausse : ZQ3FPCV3DLA0MGK1B (caractère mal lu ?)",
        ),
        (
            with_vehicle(immatriculation="GQ9-153-U0"),
            "immatriculation du véhicule mal formé : GQ9-153-U0",
        ),
    ],
)
def test_identifiants_mal_lus_bloquants(vehicule: dict[str, Any], message: str):
    _, bloquantes = _consistency(payload(vehicule=vehicule))
    assert bloquantes == [message]


def test_identite_absente_bloquante():
    ex = extraction(
        vehicule=with_vehicle(vin=None),
        date_controle=None,
        centre=with_centre(numero_agrement=None),
        resultat={"verdict": None, "defaillances": []},
    )
    assert set(controle.blockers(ex)) == {
        "VIN du véhicule absent",
        "date du contrôle absente",
        "n° d'agrément du centre absent",
        "résultat du contrôle absent",
    }


def test_mesures_plausibilite_et_saisie():
    ex = extraction(vehicule=with_vehicle(kilometrage={"valeur": 1000, "unite": "mi"}))
    assert controle.measures(ex) == [("vehicule.kilometrage", ex.vehicule.kilometrage, "distance")]
    assert controle.plausibility(ex, TODAY)[0][2] == 1609.344
    assert controle.saisie_kilometrage("84 512") == {"valeur": 84512.0, "unite": "km"}
    with pytest.raises(ValueError, match="kilométrage valide"):
        controle.saisie_kilometrage("beaucoup")


def test_libelles_des_verdicts():
    assert libelle_champ("resultat.verdict") == "résultat du contrôle"
    assert libelle_champ("resultat.defaillances[D07].gravite") == "gravité de la défaillance D07"


def test_gravite_illisible_bloque_jusqu_a_ce_qu_un_relecteur_la_saisisse():
    p = payload()
    p["resultat"]["defaillances"][0]["gravite"] = None
    p["alertes"] = ["verdict illisible : resultat.defaillances[D02].gravite (lu « MAJEUKE »)"]
    assert [v.champ for v in verdicts_bloquants(p)] == ["resultat.defaillances[D02].gravite"]
    p["resultat"]["defaillances"][0]["gravite"] = "MAJEURE"
    assert verdicts_bloquants(p) == []


# --- With the engine: reference, aliases, agreement, mileage -----------------------------------


@pytest.fixture
def registre(session: Session, tmp_path: Path) -> Session:
    write_reference(tmp_path / "ref")
    assert load(session, tmp_path / "ref")["ref_centres_controle"] == 4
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
    assert ev.non_verifie == ["centre de contrôle"]
    assert ev.to_dict()["non_verifie_registre"] == ["centre de contrôle"]


def test_controle_conforme_valide(registre: Session):
    ev = evaluate(registre, as_extraction(favorable()), today=TODAY)
    assert ev.erreurs_bloquantes == [] and ev.desaccords == []
    assert ev.valide


def test_variante_de_raison_sociale_arbitrage_puis_alias(registre: Session):
    centre = with_centre(raison_sociale="CTA BRISEMARRE")
    ev = evaluate(registre, as_extraction(favorable(centre=centre)), today=TODAY)
    assert [d.champ for d in ev.desaccords] == ["centre.raison_sociale"]
    assert any("raison sociale du centre" in b for b in ev.erreurs_bloquantes)
    upsert_alias(
        registre, "centre.raison_sociale", "CTA BRISEMARRE", BRISEMARRE.raison_sociale, "relecteur"
    )
    ev = evaluate(registre, as_extraction(favorable(centre=centre)), today=TODAY)
    assert ev.desaccords == [] and ev.erreurs_bloquantes == []


def test_centre_inconnu_de_la_reference(registre: Session):
    centre = with_centre(numero_agrement="Z88C090", raison_sociale="Garage-Contrôle de Cendrebois")
    ev = evaluate(registre, as_extraction(favorable(centre=centre)), today=TODAY)
    check = next(
        c
        for crit in ev.criteres
        for c in crit.checks
        if c.libelle == "centre présent dans la référence"
    )
    assert not check.ok
    assert ev.erreurs_bloquantes == []  # not blocking, like an unknown supplier


def test_agrement_expire_a_la_date_du_controle(registre: Session):
    centre = with_centre(
        numero_agrement="Z38C007",
        raison_sociale="Centre Technique de l'Ondine",
        ville="Montclair-sur-Ondine",
    )
    ev = evaluate(registre, as_extraction(favorable(centre=centre)), today=TODAY)
    assert ev.erreurs_bloquantes == []  # 2026-03-02, agreement until 2026-03-31
    late = favorable(centre=centre, date_controle="2026-04-02")
    ev = evaluate(registre, as_extraction(late), today=TODAY)
    assert ev.erreurs_bloquantes == ["agrément du centre Z38C007 : agrément expiré le 2026-03-31"]


def test_kilometrage_coherent_avec_les_controles_verses(registre: Session):
    commit_extraction(registre, _rapport(registre, "a.pdf"), extraction())
    plus = favorable(
        "CT_CONTRE_VISITE",
        date_controle="2026-03-20",
        controle_initial="2026-03-02",
        vehicule=with_vehicle(kilometrage={"valeur": 84900, "unite": "km"}),
    )
    assert evaluate(registre, as_extraction(plus), today=TODAY).erreurs_bloquantes == []
    moins = favorable(
        "CT_CONTRE_VISITE",
        date_controle="2026-03-20",
        controle_initial="2026-03-02",
        vehicule=with_vehicle(kilometrage={"valeur": 80000, "unite": "km"}),
    )
    ev = evaluate(registre, as_extraction(moins), today=TODAY)
    assert ev.erreurs_bloquantes == [
        "kilométrage incohérent : 80 000 km le 2026-03-20, 84 512 km relevés le 2026-03-02 "
        "(contrôle déjà versé)"
    ]
    # An earlier test with more kilometres than a later filed one is inconsistent too.
    avant = favorable(
        date_controle="2025-01-10",
        vehicule=with_vehicle(kilometrage={"valeur": 90000, "unite": "km"}),
    )
    assert any(
        "kilométrage incohérent" in b
        for b in evaluate(registre, as_extraction(avant), today=TODAY).erreurs_bloquantes
    )
    # Same document filed again, another vehicle, miles converted: no conflict.
    assert evaluate(registre, extraction(), today=TODAY).erreurs_bloquantes == []
    other = favorable(
        vehicule=with_vehicle(vin="ZQ2MWW7CTMREANCWL", kilometrage={"valeur": 10, "unite": "km"})
    )
    assert evaluate(registre, as_extraction(other), today=TODAY).erreurs_bloquantes == []
    miles = plus | {"vehicule": with_vehicle(kilometrage={"valeur": 52800, "unite": "mi"})}
    assert evaluate(registre, as_extraction(miles), today=TODAY).erreurs_bloquantes == []
