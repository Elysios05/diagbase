"""Invariants learnt from a previous system of the same kind (see docs/choix-techniques.md)."""

from __future__ import annotations

from datetime import date, timedelta

import pytest
from sqlalchemy import func, select, text

from diagbase import models as m
from diagbase.db import session_factory
from diagbase.domaines.immobilier.versement import commit_extraction
from diagbase.extraction import service as extraction_service
from diagbase.extraction.champs import StructureError, loads_tolerant
from diagbase.extraction.schemas import parse_extraction
from diagbase.models import Statut, utcnow
from diagbase.normalisation import cle_identite_bien, normalize_lot
from diagbase.ops import score_drift, set_role
from diagbase.pipeline import workers
from diagbase.pipeline.depot import deposit
from diagbase.quality.aliases import upsert_alias
from diagbase.quality.domaine import Check, Critere
from diagbase.quality.engine import evaluate
from diagbase.review import service as rv
from diagbase.review.service import Choix, RevueError
from tests.factories import FakeExtraction, add_reference, dpe_payload, pdf_bytes

VARIANTE, CANON = "Diag. Hirondelle", "Diagnostics Hirondelle"


@pytest.fixture
def fake(monkeypatch):
    f = FakeExtraction()
    monkeypatch.setattr(extraction_service, "run_extraction", f)
    return f


@pytest.fixture
def ref(session):
    add_reference(session)


def run(settings):
    workers.run_until_idle(session_factory(), settings)


def variant(**kw):
    p = dpe_payload(**kw)
    p["diagnostiqueur"]["raison_sociale"] = VARIANTE
    return p


def in_review(session, settings, fake, markers, fn=variant):
    ids = []
    for i, mk in enumerate(markers):
        fake.queue(mk, fn(date_visite=f"2024-05-{10 + i:02d}"))
        ids.append(deposit(session, f"{mk}.pdf", pdf_bytes(mk), "u", settings).rapport.id)
    session.commit()
    run(settings)
    return ids


# --- Deposit ----------------------------------------------------------------------------


def test_rejete_puis_redepose_rouvre_le_rapport(session, settings, fake, ref):
    (rid,) = in_review(session, settings, fake, ["rj"])
    rv.rejeter(session, rid, "u", "doublon supposé")
    res = deposit(session, "rj.pdf", pdf_bytes("rj"), "u", settings)
    session.commit()
    assert res.action == "remplace" and res.rapport.id == rid
    assert res.rapport.statut == Statut.DISCOVERED and "rejeté" in res.message


def test_erreur_puis_fichier_corrige_remplace(session, settings, fake, ref):
    fake.queue("er", dpe_payload())
    r = deposit(session, "er.pdf", pdf_bytes("er"), "u", settings).rapport
    session.commit()
    r.statut = Statut.ERROR.value
    session.commit()
    fake.queue("er2", dpe_payload())
    res = deposit(session, "er.pdf", pdf_bytes("er2"), "u", settings)
    assert res.action == "remplace" and res.rapport.id == r.id


# --- Tolerant parsing ---------------------------------------------------------------------


def test_json_tolerant():
    assert loads_tolerant('Voici le résultat :\n```json\n{"a": 1,}\n```') == {"a": 1}
    assert loads_tolerant("{“a”: “b”}") == {"a": "b"}
    assert loads_tolerant('﻿{"a": [1, 2,]}') == {"a": [1, 2]}
    with pytest.raises(StructureError, match="tronquée"):
        loads_tolerant('{"a": [1, 2')
    with pytest.raises(StructureError):
        loads_tolerant("{pas du json}")


def test_nombres_et_dates_a_la_francaise():
    p = dpe_payload(date_visite="12/03/2024", date_rapport="14.03.2024")
    p["resultat"]["consommation_energie"] = {"valeur": "1 230,5", "unite": "kWh/m²/an"}
    ex = parse_extraction(p)
    assert ex.date_visite == date(2024, 3, 12) and ex.date_rapport == date(2024, 3, 14)
    assert ex.resultat.consommation_energie.valeur == 1230.5
    with pytest.raises(StructureError):
        parse_extraction(dpe_payload(date_visite="31/02/2024"))


# --- Identity -----------------------------------------------------------------------------


def test_sentinelles_hors_cle_identite(session, ref):
    assert normalize_lot("NC") == normalize_lot("sans objet") == normalize_lot(None) == ""
    assert cle_identite_bien("1 rue A", "99000", "inconnu") == cle_identite_bien(
        "1 rue A", "99000", ""
    )
    e = evaluate(session, parse_extraction(dpe_payload(bien__lot="N.C.")))
    assert any("lot absent" in b for b in e.erreurs_bloquantes)
    e2 = evaluate(session, parse_extraction(dpe_payload(bien__lot=None, bien__type_bien="MAISON")))
    assert not any("lot absent" in b for b in e2.erreurs_bloquantes)


def test_reversement_ne_duplique_pas_les_enfants(session, settings, fake, ref):
    from tests.factories import elec_payload

    for mk in ("ch1", "ch2"):
        fake.queue(mk, elec_payload())
        deposit(session, f"{mk}.pdf", pdf_bytes(mk), "u", settings)
        session.commit()
        run(settings)
    assert session.scalar(select(func.count()).select_from(m.Diagnostic)) == 1
    assert session.scalar(select(func.count()).select_from(m.PointControle)) == 2
    assert session.scalar(select(func.count()).select_from(m.Mesure)) == 1  # surface


# --- Quality: fail closed -------------------------------------------------------------------


def test_reference_vide_non_verifiee_mais_pas_bloquante(session):
    # Issue #219 (Alexandre, option A): the reference criterion is not applicable, its weight
    # goes to the other criteria, the evaluation says « non vérifié contre un registre ».
    e = evaluate(session, parse_extraction(dpe_payload()))
    assert not any("référence" in b for b in e.erreurs_bloquantes)
    assert e.non_verifie == ["diagnostiqueur", "bien"]
    concordance = next(c for c in e.criteres if c.code == "concordance_reference")
    assert not concordance.applicable


def test_critere_sans_controle_non_applicable():
    c = Critere("x", "x", 30)
    assert not c.applicable and c.obtenu == 0
    c.checks.append(Check("a", True))
    assert c.applicable and c.obtenu == 30


def test_champ_vide_cote_reference_non_compare(session, ref):
    rb = session.scalar(select(m.RefBien))
    rb.ville = None
    session.commit()
    e = evaluate(session, parse_extraction(dpe_payload(bien__ville="Ailleurs")))
    assert not e.desaccords


def test_alias_transitifs_et_cycles(session):
    upsert_alias(session, "bien.ville", "St-Valbrune", "Saint Valbrun", "u")
    a2 = upsert_alias(session, "bien.ville", "Saint Valbrun", "Saint-Valbrune", "u")
    first = session.scalar(select(m.Alias).where(m.Alias.valeur_variante == "St-Valbrune"))
    assert first.valeur_canonique == "Saint-Valbrune" and a2.valeur_canonique == "Saint-Valbrune"
    a3 = upsert_alias(session, "bien.ville", "Sainte-Valbrune", "St-Valbrune", "u")
    assert a3.valeur_canonique == "Saint-Valbrune"  # followed the chain
    with pytest.raises(ValueError, match=r"cycle|identiques"):
        upsert_alias(session, "bien.ville", "Saint-Valbrune", "St-Valbrune", "u")


def _amiante(presence):
    p = dpe_payload()
    p["type_diagnostic"] = "AMIANTE"
    p["resultat"] = {"presence_amiante": presence, "materiaux": []}
    return p


def test_validite_inconnue_nest_pas_valide(session, ref):
    r = m.Rapport(
        fichier_source="v.pdf",
        chemin_stockage="v",
        empreinte_sha256="9" * 64,
        depose_par="t",
        neutralisations=[],
    )
    session.add(r)
    session.flush()
    d = commit_extraction(session, r, parse_extraction(_amiante("AUTRE: illisible")))
    assert d.date_validite is None and d.validite_illimitee is False
    session.commit()
    assert session.execute(text("SELECT est_valide FROM v_diagnostics_complets")).scalar() is None
    d = commit_extraction(session, r, parse_extraction(_amiante("ABSENCE")))
    session.commit()
    assert d.validite_illimitee is True
    assert session.execute(text("SELECT est_valide FROM v_diagnostics_complets")).scalar() == 1


# --- Review --------------------------------------------------------------------------------


def _lock(settings, rid, user="u", **kw):
    with session_factory()() as s:
        rv.acquire_lock(s, rid, user, settings, **kw)


def test_validation_forcee_motif_obligatoire(session, settings, fake, ref):
    (rid,) = in_review(session, settings, fake, ["fo"])
    _lock(settings, rid)
    with pytest.raises(RevueError, match="motif"):
        rv.force_validate(session_factory(), rid, "u", "ok", settings)
    rv.force_validate(session_factory(), rid, "u", "écriture validée par téléphone", settings)
    run(settings)
    session.expire_all()
    assert session.get(m.Rapport, rid).statut == Statut.COMMITTED
    dec = session.scalar(select(m.DecisionRevue))
    assert dec.decision == "validation_forcee" and "téléphone" in dec.valeur_retenue


def test_validation_forcee_ne_leve_pas_les_erreurs_techniques(session, settings, fake, ref):
    def bad_unit(**kw):
        p = variant(**kw)
        p["resultat"]["consommation_energie"]["unite"] = "calories"
        return p

    (rid,) = in_review(session, settings, fake, ["ft"], fn=bad_unit)
    _lock(settings, rid)
    rv.force_validate(session_factory(), rid, "u", "je force quand même", settings)
    run(settings)
    session.expire_all()
    assert session.get(m.Rapport, rid).statut == Statut.REVIEW_REQUIRED


def test_reprise_de_verrou_tracee(session, settings, fake, ref):
    (rid,) = in_review(session, settings, fake, ["lk"])
    _lock(settings, rid, "alice")
    with pytest.raises(rv.RevueVerrouillee):
        _lock(settings, rid, "bob")
    _lock(settings, rid, "bob", reprendre=True)
    session.expire_all()
    assert session.get(m.Rapport, rid).verrou_par == "bob"
    j = session.scalar(select(m.Journal).where(m.Journal.evenement == "verrou"))
    assert "repris à alice" in j.detail


def test_triage_et_decision_par_lot(session, settings, fake, ref):
    ids = in_review(session, settings, fake, ["t1", "t2", "t3"])
    _lock(settings, ids[2], "collegue")
    t = rv.triage(session)
    g = t["groupes"][0]
    assert (g["champ"], g["nb"], g["verrouilles"]) == ("diagnostiqueur.raison_sociale", 3, 1)
    res = rv.decide_group(
        session_factory(),
        g["champ"],
        g["valeur_ia"],
        g["valeur_reference"],
        Choix.REFERENCE,
        "u",
        settings,
    )
    assert res["traites"] == 2 and res["verrouilles_ignores"] == 1
    assert "1 en cours de revue par un collègue" in res["message"]
    with pytest.raises(RevueError):
        rv.decide_group(session_factory(), "bien.ville", "x", "y", Choix.REFERENCE, "u", settings)


def test_propagation_bornee_puis_rejeu_en_tache_de_fond(session, settings, fake, ref):
    ids = in_review(session, settings, fake, ["p1", "p2", "p3", "p4"])
    _lock(settings, ids[0])
    sf = session_factory()
    with sf() as s:
        alias = upsert_alias(s, "diagnostiqueur.raison_sociale", VARIANTE, CANON, "u")
        s.commit()
        del alias
    fixed, released = rv.propagate_aliases(
        sf, [("diagnostiqueur.raison_sociale", VARIANTE)], ids[0], "u", settings, max_rapports=1
    )
    assert (fixed, released) == (1, 1)
    assert rv.rejouer_alias_file(sf, settings) == 2  # catch-up of the rest, locked one skipped
    session.expire_all()
    statuts = [session.get(m.Rapport, i).statut for i in ids]
    assert statuts[0] == Statut.REVIEW_REQUIRED  # locked by its reviewer: untouched
    assert statuts[1:] == [Statut.PARSED] * 3  # 1 by propagation, 2 by catch-up
    assert rv.rejouer_alias_file(sf, settings) == 0  # nothing left: stops by itself


def test_rapport_suivant_saute_les_verrouilles(session, settings, fake, ref):
    ids = in_review(session, settings, fake, ["n1", "n2", "n3"])
    _lock(settings, ids[1], "collegue")
    assert rv.next_report(session, "u") == ids[0]
    assert rv.next_report(session, "u", ids[0]) == ids[2]
    assert rv.next_report(session, "u", ids[2]) == ids[0]


def test_revue_api_utilise_le_seuil_administrateur(client, session, settings, fake, ref):
    ids = in_review(session, settings, fake, ["s1", "s2"])
    session.add(m.Parametre(cle="seuil_qualite", valeur="100"))
    session.commit()
    h = {
        "Authorization": "Bearer "
        + client.post(
            "/api/connexion", json={"login": "relecteur", "mot_de_passe": "relecteur"}
        ).json()["jeton"]
    }
    p = dpe_payload()
    p["bien"]["surface"] = {"valeur": 3.0, "unite": "m²"}  # implausible -> score < 100
    rid = ids[1]
    with session_factory()() as s:
        r = s.get(m.Rapport, rid)
        r.json_extrait = {
            **r.json_extrait,
            "bien": {**r.json_extrait["bien"], "surface": {"valeur": 3.0, "unite": "m²"}},
        }
        s.commit()
    assert client.post(f"/api/revue/{ids[0]}/verrou", headers=h).status_code == 200
    body = {
        "decisions": [
            {
                "champ": "diagnostiqueur.raison_sociale",
                "choix": "reference_alias",
                "valeur_ia": VARIANTE,
                "valeur_reference": CANON,
            }
        ]
    }
    res = client.post(f"/api/revue/{ids[0]}/decisions", json=body, headers=h).json()
    session.expire_all()
    assert session.get(m.Rapport, rid).evaluation["seuil"] == 100
    assert res["autres_corriges"] == 1 and res["autres_sortis_de_revue"] == 0


# --- Administration ----------------------------------------------------------------------------


def _h(client, who):
    tok = client.post("/api/connexion", json={"login": who, "mot_de_passe": who}).json()["jeton"]
    return {"Authorization": f"Bearer {tok}"}


def test_actions_destructives_exigent_admin(client):
    rel = _h(client, "relecteur")
    for method, url, body in (
        ("post", "/api/admin/biens/fusionner", {"source_id": 1, "cible_id": 2}),
        (
            "post",
            "/api/admin/standardiser",
            {"champ": "bien.ville", "variante": "a", "canonique": "b", "appliquer": True},
        ),
        ("delete", "/api/admin/alias/1", None),
        ("post", "/api/admin/archiver", None),
        ("get", "/api/admin/sauvegarde", None),
        ("put", "/api/admin/parametres", {"seuil_qualite": 70}),
        ("put", "/api/admin/utilisateurs/lecteur/role", {"role": "admin"}),
    ):
        kwargs = {"headers": rel}
        if body is not None:
            kwargs["json"] = body
        assert getattr(client, method)(url, **kwargs).status_code == 403, url


def test_seuil_borne_et_journalise(client, session):
    adm = _h(client, "admin")
    assert (
        client.put("/api/admin/parametres", json={"seuil_qualite": 10}, headers=adm).status_code
        == 400
    )
    assert (
        client.put("/api/admin/parametres", json={"seuil_qualite": 70}, headers=adm).status_code
        == 200
    )
    j = session.scalar(select(m.Journal).where(m.Journal.evenement == "configuration"))
    assert j.detail == "seuil qualité : 60 → 70"


def test_dernier_admin_non_retrogradable(client, session):
    adm = _h(client, "admin")
    r = client.put("/api/admin/utilisateurs/admin/role", json={"role": "lecteur"}, headers=adm)
    assert r.status_code == 400 and "dernier administrateur" in r.json()["detail"]
    assert (
        client.put(
            "/api/admin/utilisateurs/relecteur/role", json={"role": "admin"}, headers=adm
        ).status_code
        == 200
    )
    set_role(session, "admin", m.Role.LECTEUR, "test")  # now allowed: another admin exists
    users = client.get("/api/admin/utilisateurs", headers=_h(client, "lecteur")).status_code
    assert users == 403
    with pytest.raises(ValueError):
        set_role(session, "personne", m.Role.ADMIN, "test")


def test_battement_et_derive(client, session, settings):
    assert client.get("/api/health").json()["worker_dernier_battement"] is None
    workers.run_once(session_factory(), settings)
    assert client.get("/api/health").json()["worker_dernier_battement"]
    assert score_drift(session)["message"].startswith("échantillon insuffisant")
    r = m.Rapport(
        fichier_source="d.pdf",
        chemin_stockage="d",
        empreinte_sha256="8" * 64,
        depose_par="t",
        neutralisations=[],
    )
    session.add(r)
    session.flush()
    now = utcnow()
    for i in range(25):
        session.add(
            m.ScoreHistorique(
                rapport_id=r.id, score=90, version_moteur="1", calcule_le=now - timedelta(days=10)
            )
        )
        session.add(
            m.ScoreHistorique(
                rapport_id=r.id,
                score=60 + (i % 3),
                version_moteur="1",
                calcule_le=now - timedelta(days=1),
            )
        )
    session.commit()
    d = score_drift(session)
    assert d["alerte"] and "baissé" in d["message"]
    tb = client.get("/api/tableau-de-bord").json()
    assert "derive" not in tb and tb["worker_dernier_battement_s"] is not None
