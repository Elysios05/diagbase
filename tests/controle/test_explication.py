from __future__ import annotations

from datetime import date
from typing import Any

import pytest

from diagbase import models as m
from diagbase.extraction.schemas import parse_extraction
from diagbase.quality.engine import evaluate
from diagbase.quality.explication import (
    EvaluationIncoherente,
    ScoreIndisponible,
    expliquer_evaluation,
    expliquer_score,
)
from tests.factories import add_reference, dpe_payload, elec_payload

TODAY = date(2026, 11, 1)


@pytest.fixture
def ref(session):
    add_reference(session)


def _stored(session, payload: dict[str, Any], **kw: Any) -> dict[str, Any]:
    return evaluate(session, parse_extraction(payload), today=TODAY, **kw).to_dict()


def _variantes() -> list[dict[str, Any]]:
    """Payloads covering perfect, partial, penalised, inconsistent and composite reports."""
    sans_ges = dpe_payload()
    sans_ges["resultat"]["classe_ges"] = None
    sans_ges["resultat"]["emissions_ges"] = None
    alertes = dpe_payload(niveau_confiance=0.4)
    alertes["alertes"] = ["page illisible", "tableau coupé", "valeur raturée"]
    autre_ville = dpe_payload()
    autre_ville["bien"]["ville"] = "Valbrune-les-Bains"
    return [
        dpe_payload(),
        sans_ges,
        dpe_payload(resultat__classe_energie="B"),
        dpe_payload(niveau_confiance=0.6),
        alertes,
        autre_ville,
        dpe_payload(bien__surface={"valeur": 5000.0, "unite": "m²"}),
        dpe_payload(diagnostiqueur__numero_certification="CERT-INCONNU-9"),
        elec_payload(anomalie=True),
        elec_payload(anomalie=False),
    ]


@pytest.mark.parametrize("index", range(len(_variantes())))
def test_somme_expliquee_egale_score(session, ref, index):
    stored = _stored(session, _variantes()[index])
    exp = expliquer_evaluation(stored, stored["score"])
    assert exp.score == stored["score"]
    assert exp.somme == pytest.approx(stored["score"], abs=1e-9)
    assert abs(exp.ajustement) <= 0.51
    d = exp.to_dict()
    total = sum(c["points"] for c in d["criteres"]) - sum(p["points"] for p in d["penalites"])
    assert total + d["ajustement"] == pytest.approx(stored["score"], abs=1e-9)


def test_points_par_critere_identiques_au_moteur(session, ref):
    p = dpe_payload()
    p["resultat"]["classe_ges"] = None
    p["resultat"]["emissions_ges"] = None
    stored = _stored(session, p)
    exp = expliquer_evaluation(stored)
    for raw, crit in zip(stored["criteres"], exp.criteres, strict=True):
        # All criteria applicable here: contribution == stored points of the engine.
        assert crit.points == pytest.approx(raw["obtenu"], abs=0.01)
        assert crit.poids_effectif == crit.poids
    req = next(c for c in exp.criteres if c.code == "champs_obligatoires")
    assert (req.nb_reussis, req.nb_controles) == (8, 10)
    assert req.points_perdus == pytest.approx(6)
    assert set(req.champs_en_cause) == {"resultat.classe_ges", "resultat.emissions_ges"}
    assert "8/10 contrôles réussis" in req.raison and "6 point(s) perdu(s)" in req.raison
    perdus = [c for c in req.controles if not c.reussi]
    assert [c.points_perdus for c in perdus] == [3.0, 3.0]


def test_score_parfait_explique(session, ref):
    exp = expliquer_evaluation(_stored(session, dpe_payload()))
    assert exp.score == 100 and exp.valide and exp.ajustement == 0
    assert exp.ajustement_motif == "" and not exp.champs_en_cause
    assert "validable" in exp.synthese
    assert all(c.raison.startswith("Tous les contrôles sont réussis") for c in exp.criteres)


def test_penalites_et_champs_incoherents(session, ref):
    p = dpe_payload(resultat__classe_energie="B", niveau_confiance=0.6)
    exp = expliquer_evaluation(_stored(session, p))
    assert [(x.motif, x.points) for x in exp.penalites] == [("confiance basse (0.60)", 7)]
    assert exp.total_penalites == 7
    coh = next(c for c in exp.criteres if c.code == "coherence_interne")
    assert "classe énergie ↔ consommation" in coh.raison and "correspond à D" in coh.raison
    assert {"resultat.classe_energie", "resultat.consommation_energie"} <= set(coh.champs_en_cause)


def test_desaccord_reference_et_erreur_bloquante(session, ref):
    p = dpe_payload()
    p["bien"]["ville"] = "Valbrune-les-Bains"
    exp = expliquer_evaluation(_stored(session, p))
    assert "bien.ville" in exp.champs_en_cause
    assert "ville du bien" in exp.champs_en_cause_libelles
    assert any("ville du bien" in b for b in exp.erreurs_bloquantes)
    assert not any("bien.ville" in b for b in exp.erreurs_bloquantes)
    assert not exp.valide
    assert "erreur bloquante" in exp.synthese and "revue humaine" in exp.synthese


def test_controle_neutralise_compte_reussi(session, ref):
    p = dpe_payload()
    p["bien"]["ville"] = "Valbrune-les-Bains"
    exp = expliquer_evaluation(_stored(session, p, neutralisations=["bien.ville"]))
    conc = next(c for c in exp.criteres if c.code == "concordance_reference")
    neutres = [c for c in conc.controles if c.neutralise]
    assert len(neutres) == 1 and neutres[0].reussi and neutres[0].points_perdus == 0
    assert "1 contrôle neutralisé par un relecteur" in conc.raison


def test_critere_non_applicable_poids_reparti():
    stored = {
        "score": 50,
        "seuil": 60,
        "criteres": [
            {
                "code": "a",
                "libelle": "A",
                "poids": 30,
                "checks": [{"libelle": "x", "ok": True}, {"libelle": "y", "ok": False}],
            },
            {"code": "b", "libelle": "B", "poids": 70, "checks": []},
        ],
        "penalites": [],
        "erreurs_bloquantes": [],
    }
    exp = expliquer_evaluation(stored)
    a, b = exp.criteres
    assert (a.poids_effectif, a.points) == (100, 50)
    assert not b.applicable and b.points == 0 and b.raison.startswith("Non applicable")
    assert exp.somme == 50 and "sous le seuil" in exp.synthese


def test_plancher_a_zero_explique():
    stored = {
        "score": 0,
        "seuil": 60,
        "criteres": [
            {"code": "a", "libelle": "A", "poids": 100, "checks": [{"libelle": "x", "ok": False}]}
        ],
        "penalites": [{"motif": "confiance très basse (0.20)", "points": 15}],
        "erreurs_bloquantes": [],
    }
    exp = expliquer_evaluation(stored)
    assert exp.ajustement == 15 and exp.ajustement_motif == "Le score ne descend pas sous 0."
    assert exp.somme == 0


def test_evaluation_incoherente_refusee(session, ref):
    stored = _stored(session, dpe_payload())
    with pytest.raises(EvaluationIncoherente):
        expliquer_evaluation(stored, score_enregistre=42)
    stored["score"] = 80  # stored criteria say 100: never explain a score they don't give
    with pytest.raises(EvaluationIncoherente):
        expliquer_evaluation(stored)


def test_ancienne_evaluation_sans_champs():
    stored = {
        "score": 0,
        "seuil": 60,
        "criteres": [
            {"code": "a", "libelle": "A", "poids": 100, "checks": [{"libelle": "x", "ok": False}]}
        ],
    }
    exp = expliquer_evaluation(stored)
    assert exp.criteres[0].champs_en_cause == [] and exp.penalites == []


def _rapport(**kw: Any) -> m.Rapport:
    return m.Rapport(
        fichier_source="r.pdf",
        chemin_stockage="/tmp/r.pdf",
        empreinte_sha256="0" * 64,
        depose_par="relecteur",
        **kw,
    )


def test_expliquer_score_depuis_le_rapport(session, ref):
    stored = _stored(session, dpe_payload(niveau_confiance=0.6))
    r = _rapport(evaluation=stored, score_qualite=stored["score"])
    session.add(r)
    session.flush()
    exp = expliquer_score(r)
    assert exp.rapport_id == r.id and exp.somme == r.score_qualite == 93
    assert exp.to_dict()["somme"] == 93


def test_expliquer_score_sans_evaluation(session):
    with pytest.raises(ScoreIndisponible):
        expliquer_score(_rapport())
