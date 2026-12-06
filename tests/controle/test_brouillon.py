"""Issue #39: a reviewer's unsent decisions survive an interruption and are erased on validation."""

from __future__ import annotations

import pytest

from diagbase import models as m
from diagbase.db import session_factory
from diagbase.review import service as rv
from diagbase.review.brouillon import effacer_brouillon, enregistrer_brouillon, lire_brouillon
from diagbase.review.service import Choix, Decision, RevueError
from tests.test_revue import _in_review, fake, ref  # noqa: F401  (shared fixtures/helpers)

CHAMP = "diagnostiqueur.raison_sociale"


def _d(choix=Choix.REFERENCE, champ=CHAMP, **kw):
    return Decision(
        champ, choix, valeur_ia="Diag. Hirondelle", valeur_reference="Diagnostics Hirondelle", **kw
    )


def test_enregistrer_puis_relire(session, settings, fake, ref):  # noqa: F811
    (rid,) = _in_review(session, settings, fake, ["b1"])
    assert lire_brouillon(session, rid, "alice") is None
    enregistrer_brouillon(session, rid, "alice", [_d()])
    b = lire_brouillon(session_factory()(), rid, "alice")
    assert b is not None and b.decisions == [_d()]
    assert b.to_dict()["decisions"][0]["choix"] == "reference"


def test_un_seul_brouillon_par_relecteur_et_remplacement(session, settings, fake, ref):  # noqa: F811
    (rid,) = _in_review(session, settings, fake, ["b2"])
    enregistrer_brouillon(session, rid, "alice", [_d()])
    enregistrer_brouillon(session, rid, "alice", [_d(Choix.MANUEL, valeur_saisie="Autre")])
    assert session.query(m.BrouillonRevue).count() == 1
    assert lire_brouillon(session, rid, "alice").decisions[0].choix is Choix.MANUEL


def test_brouillons_prives(session, settings, fake, ref):  # noqa: F811
    (rid,) = _in_review(session, settings, fake, ["b3"])
    enregistrer_brouillon(session, rid, "alice", [_d()])
    assert lire_brouillon(session, rid, "bob") is None
    assert effacer_brouillon(session, rid, "bob") is False
    assert lire_brouillon(session, rid, "alice") is not None


def test_effacer_et_liste_vide(session, settings, fake, ref):  # noqa: F811
    (rid,) = _in_review(session, settings, fake, ["b4"])
    enregistrer_brouillon(session, rid, "alice", [_d()])
    assert effacer_brouillon(session, rid, "alice") is True
    assert lire_brouillon(session, rid, "alice") is None
    enregistrer_brouillon(session, rid, "alice", [_d()])
    enregistrer_brouillon(session, rid, "alice", [])
    assert lire_brouillon(session, rid, "alice") is None


def test_refus(session, settings, fake, ref):  # noqa: F811
    (rid,) = _in_review(session, settings, fake, ["b5"])
    with pytest.raises(RevueError):
        enregistrer_brouillon(session, 9999, "alice", [_d()])
    with pytest.raises(RevueError):
        enregistrer_brouillon(session, rid, "alice", [_d(), _d()])
    with pytest.raises(RevueError):
        enregistrer_brouillon(session, rid, "alice", [Decision(CHAMP, "n_importe_quoi")])  # type: ignore[arg-type]


def test_le_brouillon_ne_modifie_pas_le_rapport(session, settings, fake, ref):  # noqa: F811
    (rid,) = _in_review(session, settings, fake, ["b6"])
    avant = session.get(m.Rapport, rid).json_extrait
    enregistrer_brouillon(session, rid, "alice", [_d()])
    session.expire_all()
    r = session.get(m.Rapport, rid)
    assert r.json_extrait == avant and r.statut == "REVIEW_REQUIRED"


def test_efface_a_la_validation_de_tous_les_relecteurs(session, settings, fake, ref):  # noqa: F811
    (rid,) = _in_review(session, settings, fake, ["b7"])
    enregistrer_brouillon(session, rid, "alice", [_d()])
    enregistrer_brouillon(session, rid, "bob", [_d()])
    with session_factory()() as s:
        rv.acquire_lock(s, rid, "alice", settings)
    rv.apply_decisions(session_factory(), rid, "alice", [_d()], settings)
    session.expire_all()
    assert session.query(m.BrouillonRevue).count() == 0


def test_efface_au_rejet_et_a_la_relance(session, settings, fake, ref):  # noqa: F811
    a, b = _in_review(session, settings, fake, ["b8", "b9"])
    enregistrer_brouillon(session, a, "alice", [_d()])
    enregistrer_brouillon(session, b, "alice", [_d()])
    rv.rejeter(session, a, "alice", "illisible")
    rv.relancer(session, b, "alice")
    assert session.query(m.BrouillonRevue).count() == 0


def test_efface_a_la_validation_forcee(session, settings, fake, ref):  # noqa: F811
    (rid,) = _in_review(session, settings, fake, ["b10"])
    enregistrer_brouillon(session, rid, "alice", [_d()])
    with session_factory()() as s:
        rv.acquire_lock(s, rid, "alice", settings)
    rv.force_validate(session_factory(), rid, "alice", "motif suffisant", settings)
    session.expire_all()
    assert session.query(m.BrouillonRevue).count() == 0
