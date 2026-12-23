"""Issue #15 (decision of 6 Dec): an unreadable verdict on a scan is a blocking error, so the
report always goes to review; a reviewer can fill it in or force a reasoned validation."""

from __future__ import annotations

from datetime import date
from typing import Any

import pytest
from sqlalchemy import select

from diagbase import models as m
from diagbase.db import session_factory
from diagbase.domaines.immobilier import extraction as heuristique
from diagbase.extraction import service as extraction_service
from diagbase.extraction.schemas import parse_extraction
from diagbase.models import Statut
from diagbase.pipeline import workers
from diagbase.pipeline.depot import deposit
from diagbase.quality.engine import evaluate
from diagbase.quality.explication import expliquer_evaluation
from diagbase.quality.libelles import humaniser, libelle_champ
from diagbase.quality.verdicts import ALERTE_PREFIX, est_vide, lire_alertes, verdicts_bloquants
from diagbase.review import service as rv
from diagbase.review.service import Choix, Decision
from tests.factories import FakeExtraction, add_reference, dpe_payload, elec_payload, pdf_bytes

TODAY = date(2026, 11, 1)
GES = "resultat.classe_ges"
E01 = "resultat.points_controle[E01].resultat"


def _dpe_illisible() -> dict[str, Any]:
    p = dpe_payload()
    p["resultat"]["classe_ges"] = None
    p["alertes"] = [f"verdict illisible : {GES} (lu « Œ »)"]
    return p


def _elec_illisible() -> dict[str, Any]:
    p = elec_payload()
    p["resultat"]["points_controle"][0]["resultat"] = None
    p["alertes"] = [f"verdict illisible : {E01} (lu « C0NF »)"]
    return p


# --- Reading the alerts -----------------------------------------------------------------


def test_prefixe_identique_a_celui_de_l_extraction():
    assert ALERTE_PREFIX == heuristique.UNREADABLE_VERDICT


def test_lire_alertes():
    vs = lire_alertes(
        [
            "verdict illisible : resultat.classe_energie (lu « 0 »)",
            "verdict illisible : resultat.materiaux[Dalles de sol].resultat (lu « PRES3NCE »)",
            "verdict illisible : resultat.presence_plomb",
            "verdict illisible : resultat.classe_energie (lu « 0 »)",  # duplicate
            "surface lue deux fois",  # another alert: ignored
        ]
    )
    assert [(v.champ, v.lu) for v in vs] == [
        ("resultat.classe_energie", "0"),
        ("resultat.materiaux[Dalles de sol].resultat", "PRES3NCE"),
        ("resultat.presence_plomb", None),
    ]
    assert vs[1].famille == "resultat.materiaux"
    assert vs[0].famille == "resultat.classe_energie"


def test_libelles_des_verdicts_de_liste():
    assert libelle_champ(E01) == "résultat du point de contrôle E01"
    assert libelle_champ("resultat.risques[INOND].exposition") == "exposition au risque INOND"
    assert (
        libelle_champ("resultat.materiaux[Dalles de sol].resultat")
        == "résultat du matériau « Dalles de sol »"
    )
    # Unknown list: shown as is, never hidden.
    assert libelle_champ("resultat.inconnu[X].v") == "resultat.inconnu[X].v"
    assert humaniser(f"à lire : {E01}") == "à lire : résultat du point de contrôle E01"
    assert humaniser("voir resultat.points_controle") == "voir points de contrôle"


def test_chemin_introuvable_compte_comme_vide():
    p = elec_payload()
    assert not est_vide(p, E01)
    assert est_vide(p, "resultat.points_controle[E99].resultat")  # fail closed
    assert est_vide(p, "resultat.risques[R1].exposition")


# --- Quality engine ---------------------------------------------------------------------


@pytest.fixture
def ref(session):
    add_reference(session)


def test_sans_alerte_le_rapport_est_valide(session, ref):
    assert evaluate(session, parse_extraction(dpe_payload()), today=TODAY).valide


@pytest.mark.parametrize(
    ("payload_fn", "attendu"),
    [
        (
            _dpe_illisible,
            "verdict illisible sur le scan, à lire sur le document : "
            "classe d'émissions de gaz à effet de serre (lu « Œ »)",
        ),
        (
            _elec_illisible,
            "verdict illisible sur le scan, à lire sur le document : "
            "résultat du point de contrôle E01 (lu « C0NF »)",
        ),
    ],
)
def test_verdict_illisible_bloquant(session, ref, payload_fn, attendu):
    ev = evaluate(session, parse_extraction(payload_fn()), today=TODAY)
    assert ev.score >= ev.seuil  # the score alone would let it through
    assert ev.erreurs_bloquantes == [attendu]
    assert not ev.valide

    explication = expliquer_evaluation(ev.to_dict(), ev.score)
    assert explication.erreurs_bloquantes == [attendu]
    assert not explication.valide
    assert "1 erreur bloquante" in explication.synthese


def test_verdict_rempli_par_un_relecteur_ne_bloque_plus(session, ref):
    p = _dpe_illisible()
    p["resultat"]["classe_ges"] = "E"  # the alert stays in the payload
    ev = evaluate(session, parse_extraction(p), today=TODAY)
    assert ev.erreurs_bloquantes == [] and ev.valide


def test_verdict_accepte_par_un_relecteur_ne_bloque_plus(session, ref):
    ev = evaluate(session, parse_extraction(_elec_illisible()), [E01], today=TODAY)
    assert ev.erreurs_bloquantes == []
    assert verdicts_bloquants(_elec_illisible(), [E01]) == []


# --- Review: queue, triage, correction, forced validation -------------------------------


@pytest.fixture
def fake(monkeypatch):
    f = FakeExtraction()
    monkeypatch.setattr(extraction_service, "run_extraction", f)
    return f


def _in_review(session, settings, fake, items: list[tuple[str, dict[str, Any]]]) -> list[int]:
    ids = []
    for mk, payload in items:
        fake.queue(mk, payload)
        ids.append(deposit(session, f"{mk}.pdf", pdf_bytes(mk), "u", settings).rapport.id)
    session.commit()
    workers.run_until_idle(session_factory(), settings)
    session.expire_all()
    for rid in ids:
        assert session.get(m.Rapport, rid).statut == Statut.REVIEW_REQUIRED
    return ids


def _dpe_illisible_le(jour: int) -> dict[str, Any]:
    p = _dpe_illisible()
    p["date_visite"] = f"2024-04-{jour:02d}"
    return p


def test_part_en_revue_et_apparait_dans_le_triage(session, settings, fake, ref):
    a, b = _in_review(
        session, settings, fake, [("va", _dpe_illisible_le(10)), ("vb", _dpe_illisible_le(11))]
    )
    t = rv.triage(session)
    assert t["groupes"] == []
    assert t["autres_causes"] == []
    (g,) = t["verdicts_illisibles"]
    assert g["champ"] == GES and g["nb"] == 2 and sorted(g["rapports"]) == [a, b]
    assert g["motif"] == (
        "verdict illisible sur le scan : classe d'émissions de gaz à effet de serre"
    )


def test_correction_manuelle_du_verdict_verse_le_rapport(session, settings, fake, ref):
    (rid,) = _in_review(session, settings, fake, [("vc", _dpe_illisible_le(12))])
    sf = session_factory()
    with sf() as s:
        rv.acquire_lock(s, rid, "relecteur", settings)
    rv.apply_decisions(
        sf, rid, "relecteur", [Decision(GES, Choix.MANUEL, valeur_saisie="E")], settings
    )
    workers.run_until_idle(sf, settings)
    session.expire_all()
    r = session.get(m.Rapport, rid)
    assert r.statut == Statut.COMMITTED
    assert r.evaluation["erreurs_bloquantes"] == []


@pytest.mark.parametrize("choix", [Choix.IA, Choix.IA_ALIAS])
@pytest.mark.parametrize("valeur_ia", [None, "Œ"])
def test_garder_la_lecture_ne_leve_pas_un_verdict_vide(
    session, settings, fake, ref, choix, valeur_ia
):
    """No value was read: « keep the reading » would commit an empty verdict, unexplained (#241)."""
    [rid] = _in_review(session, settings, fake, [("a", _dpe_illisible())])
    sf = session_factory()
    with sf() as s:
        rv.acquire_lock(s, rid, "relecteur", settings)
    decision = Decision(champ=GES, choix=choix, valeur_ia=valeur_ia)
    with pytest.raises(rv.RevueError, match="saisissez la valeur"):
        rv.apply_decisions(sf, rid, "relecteur", [decision], settings)
    session.expire_all()
    r = session.get(m.Rapport, rid)
    assert r.statut == Statut.REVIEW_REQUIRED.value and not r.neutralisations


def test_validation_forcee_motivee_reste_possible(session, settings, fake, ref):
    (rid,) = _in_review(session, settings, fake, [("vd", _elec_illisible())])
    sf = session_factory()
    with sf() as s:
        rv.acquire_lock(s, rid, "relecteur", settings)
    rv.force_validate(sf, rid, "relecteur", "point E01 vérifié sur le papier", settings)
    workers.run_until_idle(sf, settings)
    session.expire_all()
    r = session.get(m.Rapport, rid)
    assert r.statut == Statut.COMMITTED
    assert E01 in r.neutralisations
    details = session.scalars(select(m.Journal.detail).where(m.Journal.rapport_id == rid)).all()
    attendu = "verdicts illisibles acceptés vides : résultat du point de contrôle E01"
    assert any(attendu in (d or "") for d in details)


def test_un_autre_blocage_reste_bloquant_apres_validation_forcee(session, settings, fake, ref):
    p = _dpe_illisible_le(13)
    p["resultat"]["consommation_energie"]["unite"] = "calories"
    (rid,) = _in_review(session, settings, fake, [("ve", p)])
    sf = session_factory()
    with sf() as s:
        rv.acquire_lock(s, rid, "relecteur", settings)
    rv.force_validate(sf, rid, "relecteur", "je force quand même", settings)
    workers.run_until_idle(sf, settings)
    session.expire_all()
    assert session.get(m.Rapport, rid).statut == Statut.REVIEW_REQUIRED


# --- Manual entry: French error messages ------------------------------------------------


@pytest.mark.parametrize(
    ("champ", "saisie", "attendu"),
    [
        (
            "bien.annee_construction",
            "mille neuf cent",
            "« mille neuf cent » n'est pas une année valide : saisissez l'année de "
            "construction en chiffres, par exemple 1975",
        ),
        ("bien.annee_construction", "1975.5", "n'est pas une année valide"),
        ("bien.surface", "soixante", "« soixante » n'est pas une surface valide"),
        (
            "resultat.nombre_unites_diagnostiquees",
            "douze",
            "« douze » n'est pas valide pour nombre d'unités diagnostiquées : "
            "saisissez un nombre entier",
        ),
    ],
)
def test_saisie_invalide_message_francais(session, settings, fake, ref, champ, saisie, attendu):
    (rid,) = _in_review(session, settings, fake, [("vs", _dpe_illisible_le(14))])
    sf = session_factory()
    with sf() as s:
        rv.acquire_lock(s, rid, "relecteur", settings)
    with pytest.raises(rv.RevueError) as exc:
        rv.apply_decisions(
            sf, rid, "relecteur", [Decision(champ, Choix.MANUEL, valeur_saisie=saisie)], settings
        )
    message = str(exc.value)
    assert attendu in message
    assert "invalid literal" not in message and "could not convert" not in message
    assert champ not in message  # no technical path shown to the reviewer


def test_saisie_valide_avec_espaces(session, settings, fake, ref):
    (rid,) = _in_review(session, settings, fake, [("vt", _dpe_illisible_le(15))])
    sf = session_factory()
    with sf() as s:
        rv.acquire_lock(s, rid, "relecteur", settings)
    rv.apply_decisions(
        sf,
        rid,
        "relecteur",
        [Decision("bien.annee_construction", Choix.MANUEL, valeur_saisie=" 1975 ")],
        settings,
    )
    session.expire_all()
    assert session.get(m.Rapport, rid).json_extrait["bien"]["annee_construction"] == 1975
