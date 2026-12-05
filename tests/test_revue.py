from __future__ import annotations

import pytest
from sqlalchemy import func, select

from diagbase import models as m
from diagbase.db import session_factory
from diagbase.extraction import service as extraction_service
from diagbase.models import Statut
from diagbase.pipeline import workers
from diagbase.pipeline.depot import deposit
from diagbase.review import service as rv
from diagbase.review.service import Choix, Decision, RevueError, RevueVerrouillee
from tests.factories import FakeExtraction, add_reference, dpe_payload, pdf_bytes

VARIANTE = "Diag. Hirondelle"
CANON = "Diagnostics Hirondelle"


@pytest.fixture
def fake(monkeypatch):
    f = FakeExtraction()
    monkeypatch.setattr(extraction_service, "run_extraction", f)
    return f


@pytest.fixture
def ref(session):
    add_reference(session)


def _variant_payload(**over):
    p = dpe_payload(**over)
    p["diagnostiqueur"]["raison_sociale"] = VARIANTE
    return p


def _in_review(session, settings, fake, markers, payload_fn=_variant_payload):
    ids = []
    for i, mk in enumerate(markers):
        fake.queue(mk, payload_fn(date_visite=f"2024-03-{10 + i:02d}"))
        ids.append(deposit(session, f"{mk}.pdf", pdf_bytes(mk), "relecteur", settings).rapport.id)
    session.commit()
    workers.run_until_idle(session_factory(), settings)
    session.expire_all()
    for rid in ids:
        assert session.get(m.Rapport, rid).statut == Statut.REVIEW_REQUIRED
    return ids


def _decide(
    settings,
    rid,
    choix,
    champ="diagnostiqueur.raison_sociale",
    ia=VARIANTE,
    ref=CANON,
    user="relecteur",
    **kw,
):
    sf = session_factory()
    with sf() as s:
        rv.acquire_lock(s, rid, user, settings)
    return rv.apply_decisions(
        sf, rid, user, [Decision(champ, choix, valeur_ia=ia, valeur_reference=ref)], settings, **kw
    )


def test_desaccord_identite_envoie_en_revue_apres_trois_essais(session, settings, fake, ref):
    (rid,) = _in_review(session, settings, fake, ["r1"])
    r = session.get(m.Rapport, rid)
    assert r.retry_donnees == 3
    screen = rv.review_screen(session, r)
    assert screen["raison"] == "données"
    d = screen["desaccords"][0]
    assert (d["champ"], d["valeur_ia"], d["valeur_reference"]) == (
        "diagnostiqueur.raison_sociale",
        VARIANTE,
        CANON,
    )
    assert d["alias_possible"] is True
    assert any(c["champ"] == "bien.ville" for c in screen["champs"])


def test_reference_alias_corrige_les_autres_rapports(session, settings, fake, ref):
    ids = _in_review(session, settings, fake, ["a", "b", "c"])
    res = _decide(settings, ids[0], Choix.REFERENCE_ALIAS)
    assert res.propagation_ok and res.autres_corriges == 2 and res.autres_sortis_de_revue == 2
    assert "2 autre(s) rapport(s) corrigé(s)" in res.message
    workers.run_until_idle(session_factory(), settings)
    session.expire_all()
    statuts = [session.get(m.Rapport, i).statut for i in ids]
    assert statuts == [Statut.COMMITTED] * 3
    g = session.scalar(select(m.Diagnostiqueur))
    assert g.raison_sociale == CANON
    alias = session.scalar(select(m.Alias))
    assert (alias.valeur_variante, alias.valeur_canonique) == (VARIANTE, CANON)
    dec = session.scalar(select(m.DecisionRevue))
    assert dec.decision == "reference_alias" and dec.alias_id == alias.id
    # A new report with the same variant is now corrected automatically, no review needed.
    fake.queue("d", _variant_payload(date_visite="2024-04-01"))
    deposit(session, "d.pdf", pdf_bytes("d"), "relecteur", settings)
    session.commit()
    workers.run_until_idle(session_factory(), settings)
    session.expire_all()
    last = session.scalar(select(m.Rapport).order_by(m.Rapport.id.desc()))
    assert last.statut == Statut.COMMITTED and last.retry_donnees == 0
    assert last.json_extrait["diagnostiqueur"]["raison_sociale"] == CANON


def test_reference_sans_alias_ne_corrige_que_ce_rapport(session, settings, fake, ref):
    ids = _in_review(session, settings, fake, ["e", "f"])
    res = _decide(settings, ids[0], Choix.REFERENCE)
    assert res.autres_corriges == 0 and res.message == "Décision enregistrée."
    workers.run_until_idle(session_factory(), settings)
    session.expire_all()
    assert session.get(m.Rapport, ids[0]).statut == Statut.COMMITTED
    assert session.get(m.Rapport, ids[1]).statut == Statut.REVIEW_REQUIRED
    assert session.scalar(select(func.count()).select_from(m.Alias)) == 0


def test_ia_alias_reference_mal_ecrite(session, settings, fake, ref):
    row = session.scalar(select(m.RefDiagnostiqueur))
    row.raison_sociale = "Diagnostics Hirondele"  # misspelt reference
    session.commit()
    ids = _in_review(session, settings, fake, ["g", "h"], payload_fn=dpe_payload)
    res = _decide(settings, ids[0], Choix.IA_ALIAS, ia=CANON, ref="Diagnostics Hirondele")
    assert res.autres_corriges == 1 and res.autres_sortis_de_revue == 1
    workers.run_until_idle(session_factory(), settings)
    session.expire_all()
    assert all(session.get(m.Rapport, i).statut == Statut.COMMITTED for i in ids)
    assert session.scalar(select(m.Diagnostiqueur)).raison_sociale == CANON


def test_ia_cas_isole_neutralise_le_critere(session, settings, fake, ref):
    ids = _in_review(session, settings, fake, ["i", "j"])
    res = _decide(settings, ids[0], Choix.IA)
    assert res.autres_corriges == 0
    workers.run_until_idle(session_factory(), settings)
    session.expire_all()
    r = session.get(m.Rapport, ids[0])
    assert r.statut == Statut.COMMITTED
    assert r.neutralisations == ["diagnostiqueur.raison_sociale"]
    assert session.get(m.Rapport, ids[1]).statut == Statut.REVIEW_REQUIRED
    assert session.scalar(select(m.Diagnostiqueur)).raison_sociale == VARIANTE


def test_echec_propagation_laisse_la_decision_valide(session, settings, fake, ref, monkeypatch):
    ids = _in_review(session, settings, fake, ["k", "l"])

    def boom(*a, **k):
        raise RuntimeError("base indisponible")

    monkeypatch.setattr(rv, "propagate_aliases", boom)
    res = _decide(settings, ids[0], Choix.REFERENCE_ALIAS)
    assert not res.propagation_ok
    assert "Votre décision est enregistrée" in res.message and "base indisponible" in res.message
    session.expire_all()
    assert session.get(m.Rapport, ids[0]).statut == Statut.PARSED
    assert session.scalar(select(func.count()).select_from(m.Alias)) == 1


def test_verrou_de_revue(session, settings, fake, ref):
    (rid,) = _in_review(session, settings, fake, ["m"])
    sf = session_factory()
    with sf() as s:
        rv.acquire_lock(s, rid, "alice", settings)
    with sf() as s, pytest.raises(RevueVerrouillee, match="alice"):
        rv.acquire_lock(s, rid, "bob", settings)
    with pytest.raises(RevueVerrouillee):
        rv.apply_decisions(sf, rid, "bob", [], settings)
    with sf() as s:
        rv.release_lock(s, rid, "alice")
        rv.acquire_lock(s, rid, "bob", settings)
    with sf() as s, pytest.raises(RevueVerrouillee):
        rv.rejeter(s, rid, "alice", "doublon")


def test_saisie_manuelle_et_json_invalide(session, settings, fake, ref):
    (rid,) = _in_review(session, settings, fake, ["n"])
    sf = session_factory()
    with sf() as s:
        rv.acquire_lock(s, rid, "relecteur", settings)
    with pytest.raises(RevueError, match="invalide"):
        rv.apply_decisions(
            sf,
            rid,
            "relecteur",
            [Decision("bien.type_bien", Choix.MANUEL, valeur_saisie="CHATEAU")],
            settings,
        )
    res = rv.apply_decisions(
        sf,
        rid,
        "relecteur",
        [
            Decision("diagnostiqueur.raison_sociale", Choix.MANUEL, valeur_saisie=CANON),
            Decision("bien.surface", Choix.MANUEL, valeur_saisie="64,0"),
            Decision("bien.annee_construction", Choix.MANUEL, valeur_saisie="1975"),
        ],
        settings,
    )
    assert res.statut == "PARSED"
    session.expire_all()
    r = session.get(m.Rapport, rid)
    assert r.json_extrait["bien"]["surface"] == {"valeur": 64.0, "unite": "m²"}
    assert r.revu_par_humain


def test_relancer_et_rejeter(session, settings, fake, ref):
    ids = _in_review(session, settings, fake, ["o", "p"])
    rv.relancer(session, ids[0], "relecteur")
    r = session.get(m.Rapport, ids[0])
    assert r.statut == Statut.DISCOVERED and r.retry_donnees == 0
    rv.rejeter(session, ids[1], "relecteur", "document illisible")
    assert session.get(m.Rapport, ids[1]).statut == Statut.REJECTED
    with pytest.raises(RevueError):
        rv.rejeter(session, ids[1], "relecteur", "x")
    with pytest.raises(RevueError):
        rv.relancer(session, ids[1], "relecteur")
    with pytest.raises(RevueError):
        rv.relancer(session, 999, "relecteur")


def test_relancer_versement_en_erreur(session, settings, fake, ref):
    fake.queue("q", dpe_payload())
    r = deposit(session, "q.pdf", pdf_bytes("q"), "u", settings).rapport
    session.commit()
    r.statut = Statut.ERROR.value
    session.commit()
    rv.relancer(session, r.id, "relecteur")
    assert session.get(m.Rapport, r.id).statut == Statut.VALIDATED


def test_extraction_inexploitable_non_revisable(session, settings, fake, ref):
    fake.queue("s", "pas du json")
    r = deposit(session, "s.pdf", pdf_bytes("s"), "u", settings).rapport
    session.commit()
    workers.run_until_idle(session_factory(), settings)
    sf = session_factory()
    with sf() as s:
        rv.acquire_lock(s, r.id, "relecteur", settings)
        screen = rv.review_screen(s, s.get(m.Rapport, r.id))
        assert screen["raison"] == "structure"
    with pytest.raises(RevueError, match="inexploitable"):
        rv.apply_decisions(sf, r.id, "relecteur", [], settings)


def test_lock_rapport_absent_ou_pas_en_revue(session, settings, fake, ref):
    sf = session_factory()
    with sf() as s, pytest.raises(RevueError, match="introuvable"):
        rv.acquire_lock(s, 999, "u", settings)
    fake.queue("t", dpe_payload())
    r = deposit(session, "t.pdf", pdf_bytes("t"), "u", settings).rapport
    session.commit()
    with sf() as s, pytest.raises(RevueError, match="pas en revue"):
        rv.acquire_lock(s, r.id, "u", settings)


def test_find_excerpt():
    texte = "Rapport\nRaison sociale : Diag. Hirondelle — agence nord\nSurface : 64 m²"
    assert rv.find_excerpt(texte, "diag. hirondelle").startswith("Raison sociale")
    assert "64 m²" in rv.find_excerpt(texte, {"valeur": 64.0, "unite": "m²"})
    assert "12,5" in rv.find_excerpt("Surface : 12,5 m²", 12.5)
    assert rv.find_excerpt(texte, "Hirondelle du Sud") is not None
    assert rv.find_excerpt(texte, "zzz") is None
    assert rv.find_excerpt(None, "x") is None
