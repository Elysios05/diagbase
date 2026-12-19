from __future__ import annotations

from datetime import date

import pytest
from sqlalchemy import select, text

from diagbase import models as m
from diagbase.domaines.immobilier.controle import ALIAS_FIELDS
from diagbase.domaines.immobilier.versement import VersementError, commit_extraction
from diagbase.extraction.champs import StructureError
from diagbase.extraction.schemas import parse_extraction
from diagbase.quality.aliases import AliasIndex, apply_aliases, upsert_alias
from diagbase.quality.engine import WEIGHTS, WeightsError, check_weights, evaluate
from diagbase.unites import UnknownUnit, is_known, to_canonical, unit_key
from tests.factories import add_reference, dpe_payload, elec_payload

TODAY = date(2026, 11, 1)


@pytest.fixture
def ref(session):
    add_reference(session)


def ev(session, payload, **kw):
    return evaluate(session, parse_extraction(payload), today=TODAY, **kw)


def test_poids_totalisent_100():
    assert sum(WEIGHTS.values()) == 100
    check_weights()
    with pytest.raises(WeightsError):
        check_weights({"a": 50, "b": 40})


def test_score_parfait(session, ref):
    e = ev(session, dpe_payload())
    assert e.score == 100 and e.valide and not e.desaccords
    d = e.to_dict()
    assert {c["code"] for c in d["criteres"]} == set(WEIGHTS)
    assert sum(c["poids"] for c in d["criteres"]) == 100


def test_champs_obligatoires_manquants(session, ref):
    p = dpe_payload()
    p["resultat"]["classe_ges"] = None
    p["resultat"]["emissions_ges"] = None
    e = ev(session, p)
    crit = next(c for c in e.criteres if c.code == "champs_obligatoires")
    assert crit.obtenu == pytest.approx(30 * 8 / 10)
    assert e.score < 100 and not e.erreurs_bloquantes


def test_classe_dpe_incoherente(session, ref):
    e = ev(session, dpe_payload(resultat__classe_energie="B"))
    coh = next(c for c in e.criteres if c.code == "coherence_interne")
    failed = [c for c in coh.checks if not c.ok]
    assert failed and "correspond à D" in failed[0].detail


def test_unite_differente_convertie(session, ref):
    p = dpe_payload()
    p["resultat"]["consommation_energie"] = {"valeur": 230000, "unite": "Wh/m²/an"}
    assert ev(session, p).score == 100


def test_unite_inconnue_bloquante(session, ref):
    p = dpe_payload()
    p["resultat"]["consommation_energie"] = {"valeur": 230, "unite": "calories"}
    e = ev(session, p)
    assert not e.valide and any("unité inconnue" in b for b in e.erreurs_bloquantes)


def test_date_future_bloquante(session, ref):
    e = ev(session, dpe_payload(date_visite="2027-01-01", date_rapport=None))
    assert "date de visite dans le futur" in e.erreurs_bloquantes


def test_desaccord_reference_et_alias(session, ref):
    p = dpe_payload()
    p["diagnostiqueur"]["raison_sociale"] = "Diag. Hirondelle"
    e = ev(session, p)
    assert [d.champ for d in e.desaccords] == ["diagnostiqueur.raison_sociale"]
    d = e.desaccords[0]
    assert d.valeur_ia == "Diag. Hirondelle" and d.valeur_reference == "Diagnostics Hirondelle"
    # Alias variant -> canonical: the AI value is now recognised.
    upsert_alias(
        session,
        "diagnostiqueur.raison_sociale",
        "Diag. Hirondelle",
        "Diagnostics Hirondelle",
        "relecteur",
    )
    assert not ev(session, p).desaccords
    canon, applied = apply_aliases(session, p)
    assert canon["diagnostiqueur"]["raison_sociale"] == "Diagnostics Hirondelle"
    assert applied[0]["variante"] == "Diag. Hirondelle"
    alias = session.scalar(select(m.Alias))
    assert alias.nb_utilisations == 1


def test_alias_cote_reference(session, ref):
    """Garder l'IA + alias: the reference entry was misspelt."""
    row = session.scalar(select(m.RefDiagnostiqueur))
    row.raison_sociale = "Diagnostics Hirondele"
    session.commit()
    assert ev(session, dpe_payload()).desaccords
    upsert_alias(
        session,
        "diagnostiqueur.raison_sociale",
        "Diagnostics Hirondele",
        "Diagnostics Hirondelle",
        "relecteur",
    )
    assert not ev(session, dpe_payload()).desaccords


def test_neutralisation(session, ref):
    p = dpe_payload(bien__ville="Valbrune-les-Bains")
    assert ev(session, p).desaccords
    e = ev(session, p, neutralisations=["bien.ville"])
    assert not e.desaccords and e.score == 100


def test_alias_refus(session):
    with pytest.raises(ValueError):
        upsert_alias(session, "resultat.classe_energie", "x", "y", "u")
    with pytest.raises(ValueError):
        upsert_alias(session, "bien.ville", "Valbrune", "VALBRUNE", "u")
    assert "bien.ville" in ALIAS_FIELDS
    assert AliasIndex(session).canonical("bien.ville", None) is None


def test_bien_absent_du_registre(session, ref):
    p = dpe_payload(bien__adresse="7 impasse Inconnue", bien__code_postal="99999")
    e = ev(session, p)
    ref_c = next(c for c in e.criteres if c.code == "concordance_reference")
    assert any(not c.ok and "registre" in c.libelle for c in ref_c.checks)
    assert e.score < 100


def test_meilleur_appariement_multi_candidats(session, ref):
    from diagbase.normalisation import normalize_address

    session.add(
        m.RefBien(
            ref_bien="B002",
            adresse="12 rue des Tilleuls",
            code_postal="99001",
            adresse_normalisee=normalize_address("12 rue des Tilleuls", "99001"),
            ville="Valbrune",
            lot="13",
            annee_construction=1990,
        )
    )
    session.commit()
    e = ev(session, dpe_payload())
    assert not e.desaccords  # lot 12 matches B001, not B002 (annee 1990)


def test_diagnostiqueur_inconnu_et_certification_expiree(session, ref):
    e = ev(session, dpe_payload(diagnostiqueur__numero_certification="CERT-ZZZ"))
    assert e.score < 100
    e2 = ev(
        session,
        dpe_payload(date_visite="2031-01-01", date_rapport=None),
    )
    assert "date de visite dans le futur" in e2.erreurs_bloquantes


def test_plausibilite_et_penalites(session, ref):
    p = dpe_payload(niveau_confiance=0.4, alertes=["valeur peu lisible", "page 2 tronquée"])
    p["bien"]["surface"] = {"valeur": 3.0, "unite": "m²"}
    e = ev(session, p)
    assert {x["points"] for x in e.penalites} == {15, 6}
    pla = next(c for c in e.criteres if c.code == "plausibilite")
    assert any(not c.ok for c in pla.checks)
    p2 = dpe_payload(niveau_confiance=0.6)
    assert ev(session, p2).penalites[0]["points"] == 7


def test_composite_points_sans_resultat(session, ref):
    p = elec_payload()
    p["resultat"]["points_controle"][0]["resultat"] = "AUTRE: illisible"
    e = ev(session, p)
    coh = next(c for c in e.criteres if c.code == "coherence_interne")
    assert any(not c.ok for c in coh.checks)
    p["resultat"]["points_controle"] = []
    assert "aucun point de contrôle extrait" in ev(session, p).erreurs_bloquantes


def _amiante(presence, materiaux):
    p = dpe_payload()
    p["type_diagnostic"] = "AMIANTE"
    p["resultat"] = {"presence_amiante": presence, "materiaux": materiaux}
    return p


def _plomb(valeur, unite, presence=None):
    p = dpe_payload()
    p["type_diagnostic"] = "PLOMB"
    p["resultat"] = {
        "concentration_max": {"valeur": valeur, "unite": unite},
        "nombre_unites_diagnostiquees": 42,
        "presence_plomb": presence,
    }
    return p


def test_coherence_amiante_et_plomb(session, ref):
    ok = _amiante(
        "PRESENCE", [{"materiau": "Dalles", "localisation": "Cave", "resultat": "PRESENCE"}]
    )
    assert ev(session, ok).score == 100
    ko = _amiante("ABSENCE", [{"materiau": "Dalles", "resultat": "PRESENCE"}])
    assert ev(session, ko).score < 100
    assert ev(session, _plomb(1500, "µg/cm²", "PRESENCE")).score == 100
    assert ev(session, _plomb(0.2, "mg/cm²", "PRESENCE")).score < 100


def test_versement_par_archetype(session, ref):
    r = m.Rapport(
        fichier_source="x.pdf",
        chemin_stockage="x",
        empreinte_sha256="1" * 64,
        depose_par="t",
        neutralisations=[],
    )
    session.add(r)
    session.flush()
    d = commit_extraction(session, r, parse_extraction(_plomb(1500, "µg/cm²")))
    assert d.valeur == 1.5 and d.unite == "mg/cm²" and d.resultat_binaire is True
    assert d.date_validite == date(2025, 3, 12)
    mes = {x.parametre: x for x in d.mesures}
    assert mes["concentration_max"].valeur_origine == 1500
    assert mes["concentration_max"].unite_origine == "µg/cm²"
    a = commit_extraction(
        session,
        r,
        parse_extraction(_amiante("ABSENCE", [{"materiau": "Plâtre", "resultat": "ABSENCE"}])),
    )
    assert a.resultat_binaire is False and a.date_validite is None
    assert a.points_controle[0].libelle == "Plâtre"
    t = dpe_payload()
    t["type_diagnostic"] = "TERMITES"
    t["resultat"] = {"presence_termites": "ABSENCE"}
    td = commit_extraction(session, r, parse_extraction(t))
    assert td.date_validite == date(2024, 9, 12)
    session.commit()
    rows = session.execute(
        text("SELECT type_diagnostic, verdict FROM v_diagnostics_complets ORDER BY diagnostic_id")
    ).all()
    # One report -> the last diagnostic supersedes the previous ones of the same report.
    assert [tuple(x) for x in rows] == [("TERMITES", "absence")]


def test_versement_erreurs(session):
    r = m.Rapport(
        fichier_source="y.pdf",
        chemin_stockage="y",
        empreinte_sha256="2" * 64,
        depose_par="t",
        neutralisations=[],
    )
    session.add(r)
    session.flush()
    with pytest.raises(VersementError, match="date de visite"):
        commit_extraction(session, r, parse_extraction(dpe_payload(date_visite=None)))
    with pytest.raises(VersementError, match="certification"):
        commit_extraction(
            session, r, parse_extraction(dpe_payload(diagnostiqueur__numero_certification=None))
        )
    with pytest.raises(VersementError, match="adresse"):
        commit_extraction(session, r, parse_extraction(dpe_payload(bien__adresse=None)))
    p = dpe_payload()
    p["resultat"]["consommation_energie"]["unite"] = "joules"
    with pytest.raises(VersementError, match="unité inconnue"):
        commit_extraction(session, r, parse_extraction(p))


def test_unites():
    assert unit_key("kWhEP/m².an") == "kwh/m2/an"
    assert to_canonical(2, "g/m²", "plomb_surfacique") == (0.2, "mg/cm²")
    assert is_known("kg éqCO2/m²/an", "ges_surfacique")
    assert not is_known(None, "surface")
    with pytest.raises(UnknownUnit):
        to_canonical(1, "", "surface")


def _erp(risques, zone=3):
    p = dpe_payload()
    p["type_diagnostic"] = "ERP"
    p["resultat"] = {"risques": risques, "zone_sismicite": zone, "potentiel_radon": 2}
    return p


def _carrez(valeur, unite="m²"):
    p = dpe_payload()
    p["type_diagnostic"] = "CARREZ"
    p["resultat"] = {
        "surface_carrez": {"valeur": valeur, "unite": unite},
        "surface_hors_carrez": {"valeur": 3.5, "unite": "m2"},
    }
    return p


def test_types_erp_carrez_termites(session, ref):
    risques = [
        {"code": "R01", "libelle": "Inondation", "exposition": "PRESENCE"},
        {"code": "R02", "libelle": "Mouvement de terrain", "exposition": "ABSENCE"},
    ]
    assert ev(session, _erp(risques)).score == 100
    assert "aucun risque extrait" in " ".join(ev(session, _erp([])).erreurs_bloquantes)
    assert ev(session, _carrez(60.0)).score == 100
    incoherent = ev(session, _carrez(90.0))  # more than the 64 m² habitable
    assert any(not c.ok for c in incoherent.criteres[1].checks)
    with pytest.raises(StructureError):
        parse_extraction(_erp(risques, zone=9))

    r = m.Rapport(
        fichier_source="t.pdf",
        chemin_stockage="t",
        empreinte_sha256="3" * 64,
        depose_par="t",
        neutralisations=[],
    )
    session.add(r)
    session.flush()
    d = commit_extraction(session, r, parse_extraction(_erp(risques)))
    assert d.resultat_binaire is True and d.date_validite == date(2024, 9, 12)
    assert {x.parametre for x in d.mesures} >= {"zone_sismicite", "potentiel_radon"}
    session.commit()
    row = session.execute(
        text("SELECT verdict, zone_sismicite, nb_points_controle FROM v_diagnostics_complets")
    ).one()
    assert tuple(row) == ("exposé", 3, 2)

    r2 = m.Rapport(
        fichier_source="c.pdf",
        chemin_stockage="c",
        empreinte_sha256="4" * 64,
        depose_par="t",
        neutralisations=[],
    )
    session.add(r2)
    session.flush()
    p = _carrez(60.4)
    p["date_visite"] = "2024-03-13"
    c = commit_extraction(session, r2, parse_extraction(p))
    assert (c.valeur, c.unite, c.date_validite, c.validite_illimitee) == (60.4, "m²", None, True)
    hors = next(x for x in c.mesures if x.parametre == "surface_hors_carrez")
    assert hors.unite_origine == "m2" and hors.unite == "m²"
    session.commit()
    assert (
        session.execute(
            text("SELECT est_valide FROM v_diagnostics_complets WHERE type_diagnostic = 'CARREZ'")
        ).scalar()
        == 1
    )
