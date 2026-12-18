"""Issue #74: no alias between two different parcels without an explicit, journaled confirmation."""

from __future__ import annotations

import pytest

from diagbase import models as m
from diagbase.db import session_factory
from diagbase.domaines.immobilier.controle import AliasCadastreAConfirmer
from diagbase.review import service as rv
from diagbase.review.garde_alias import verifier_alias as verifier_alias_cadastre
from diagbase.review.service import AliasARevoir, Choix, Decision
from tests.test_revue import _in_review, fake, ref  # noqa: F401  (shared fixtures/helpers)

CHAMP = "bien.reference_cadastrale"


def test_deux_parcelles_differentes_exigent_une_confirmation():
    with pytest.raises(AliasCadastreAConfirmer) as exc:
        verifier_alias_cadastre(CHAMP, "MH 0019", "SV 0306")
    assert "deux références cadastrales différentes" in str(exc.value)
    assert exc.value.code == "alias_cadastre_a_confirmer"


def test_motif_vide_ou_blanc_ne_confirme_pas():
    for motif in ("", "   ", None):
        with pytest.raises(AliasCadastreAConfirmer):
            verifier_alias_cadastre(CHAMP, "MH 0019", "SV 0306", motif)


def test_confirmation_avec_motif_renvoie_le_motif():
    assert verifier_alias_cadastre(CHAMP, "MH 0019", "SV 0306", " parcelle divisée ") == (
        "parcelle divisée"
    )


@pytest.mark.parametrize(
    ("champ", "variante", "canonique"),
    [
        (CHAMP, "kb0298", "KB 0298"),  # same parcel, different spelling
        (CHAMP, "KB-0298", "kb 0298"),
        (CHAMP, "n° inconnu", "SV 0306"),  # not well-formed: judgement stays with the reviewer
        ("diagnostiqueur.raison_sociale", "Diag. Hirondelle", "Diagnostics Hirondelle"),
    ],
)
def test_pas_de_garde_pour_une_simple_variante(champ, variante, canonique):
    assert verifier_alias_cadastre(champ, variante, canonique) is None


def _appliquer(sf, rid, user, decisions, settings):
    with sf() as s:
        rv.acquire_lock(s, rid, user, settings)
    return rv.apply_decisions(sf, rid, user, decisions, settings)


def _decision(choix, **kw):
    return Decision(CHAMP, choix, valeur_ia="MH 0019", valeur_reference="SV 0306", **kw)


@pytest.mark.parametrize("choix", [Choix.REFERENCE_ALIAS, Choix.IA_ALIAS])
def test_refus_sans_confirmation_rien_n_est_ecrit(session, settings, fake, ref, choix):  # noqa: F811
    (rid,) = _in_review(session, settings, fake, ["g1" + choix.value])
    with pytest.raises(AliasARevoir) as exc:
        _appliquer(session_factory(), rid, "alice", [_decision(choix)], settings)
    assert exc.value.code == "alias_cadastre_a_confirmer"
    session.expire_all()
    assert session.query(m.Alias).filter_by(champ=CHAMP).count() == 0
    assert session.query(m.DecisionRevue).filter_by(rapport_id=rid).count() == 0


def test_confirmation_cree_l_alias_et_journalise_le_motif(session, settings, fake, ref):  # noqa: F811
    (rid,) = _in_review(session, settings, fake, ["g2"])
    _appliquer(
        session_factory(),
        rid,
        "alice",
        [_decision(Choix.REFERENCE_ALIAS, confirmation_alias="parcelle renumérotée")],
        settings,
    )
    session.expire_all()
    alias = session.query(m.Alias).filter_by(champ=CHAMP).one()
    assert (alias.valeur_variante, alias.valeur_canonique) == ("MH 0019", "SV 0306")
    details = [j.detail for j in session.query(m.Journal).filter_by(evenement="alias")]
    assert any("confirmé, motif : parcelle renumérotée" in (d or "") for d in details)


def test_choix_sans_alias_non_concerne(session, settings, fake, ref):  # noqa: F811
    (rid,) = _in_review(session, settings, fake, ["g3"])
    _appliquer(session_factory(), rid, "alice", [_decision(Choix.REFERENCE)], settings)
    session.expire_all()
    assert session.query(m.Alias).filter_by(champ=CHAMP).count() == 0
