"""Duplicate diagnosticians: detection, preview, confirmed merge, undo (issue #77)."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import date

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from diagbase import models as m
from diagbase.db import Base
from diagbase.demo_seed import ajouter_doublons_diagnostiqueurs
from diagbase.doublons_diagnostiqueurs import (
    FusionNonConfirmee,
    apercu_fusion,
    cle_doublon,
    detecter_doublons,
    fusionner_diagnostiqueurs,
)
from diagbase.fusions import annuler_fusion
from tests.donnees.test_fusions import dump


@pytest.fixture
def session() -> Iterator[Session]:
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    with Session(engine) as s:
        yield s


def _dq(session: Session, nom: str, numero: str, organisme: str | None = "Certif Fictive", **over):
    dq = m.Diagnostiqueur(
        raison_sociale=nom, numero_certification=numero, organisme_certificateur=organisme, **over
    )
    session.add(dq)
    session.flush()
    return dq


def _diag(session: Session, dq: m.Diagnostiqueur, bien: m.Bien, n: int, type_: str = "DPE"):
    rapport = m.Rapport(
        fichier_source=f"r{n}.pdf",
        chemin_stockage=f"/tmp/r{n}.pdf",
        empreinte_sha256=f"{n:064d}",
        depose_par="admin",
    )
    session.add(rapport)
    session.flush()
    diag = m.Diagnostic(
        rapport_id=rapport.id,
        bien_id=bien.id,
        diagnostiqueur_id=dq.id,
        type_diagnostic=type_,
        date_visite=date(2024, 3, 1),
        archetype="valeur",
        classe="D",
    )
    session.add(diag)
    session.flush()
    return diag


@pytest.fixture
def jeu(session: Session) -> dict[str, int]:
    bien = m.Bien(
        adresse="1 allée des Essais",
        adresse_normalisee="1 allee des essais",
        code_postal="99001",
        ville="Valbrune",
        cle_identite="bien-1",
    )
    session.add(bien)
    session.flush()
    cible = _dq(session, "Cabinet Fictif A", "FIC-0001", nom_operateur=None)
    source = _dq(session, "CABINET FICTIF  A.", "FIC-0002", nom_operateur="Jeanne Test")
    autre = _dq(session, "Cabinet Fictif A", "FIC-0003", organisme="Autre Organisme")
    _diag(session, cible, bien, 1)
    _diag(session, source, bien, 2)  # same property, type and date: will be merged
    _diag(session, source, bien, 3, type_="PLOMB")  # simply moved
    session.commit()
    return {"cible": cible.id, "source": source.id, "autre": autre.id}


def test_cle_doublon_ignore_casse_accents_ponctuation():
    assert cle_doublon("Cabinet Éclair, SARL", "Certif-Fictive") == cle_doublon(
        "cabinet eclair sarl", "CERTIF FICTIVE"
    )
    assert cle_doublon("Cabinet", None) is None
    assert cle_doublon("", "Certif") is None


def test_detection_meme_nom_et_meme_organisme_seulement(session: Session, jeu):
    groupes = detecter_doublons(session)
    assert len(groupes) == 1
    ids = [x.id for x in groupes[0].membres]
    assert ids == [jeu["cible"], jeu["source"]]  # "autre" has another body
    assert groupes[0].cible_suggeree_id == jeu["source"]  # 2 diagnostics against 1


def test_apercu_ne_change_rien(session: Session, jeu):
    avant = dump(session)
    apercu = apercu_fusion(session, jeu["source"], jeu["cible"])
    assert apercu.doublon_probable
    assert (apercu.diagnostics_deplaces, apercu.diagnostics_fusionnes) == (1, 1)
    assert apercu.champs_completes == ["nom_operateur"]
    assert dump(session) == avant


def test_apercu_previent_si_pas_un_doublon_probable(session: Session, jeu):
    apercu = apercu_fusion(session, jeu["autre"], jeu["cible"])
    assert not apercu.doublon_probable
    assert apercu.avertissements


def test_aucune_fusion_sans_confirmation(session: Session, jeu):
    avant = dump(session)
    with pytest.raises(FusionNonConfirmee):
        fusionner_diagnostiqueurs(session, jeu["source"], jeu["cible"], "admin")
    with pytest.raises(FusionNonConfirmee):
        fusionner_diagnostiqueurs(session, jeu["source"], jeu["cible"], "admin", confirme=False)
    assert dump(session) == avant
    assert session.scalars(select(m.Fusion)).first() is None


def test_fusion_puis_annulation_redonne_l_etat_d_avant(session: Session, jeu):
    avant = dump(session)
    res = fusionner_diagnostiqueurs(session, jeu["source"], jeu["cible"], "admin", confirme=True)
    session.commit()
    assert (res["deplaces"], res["fusionnes"]) == (1, 1)
    apres = dump(session)
    assert [d["id"] for d in apres["diagnostiqueurs"]] == [jeu["cible"], jeu["autre"]]
    assert len(apres["diagnostics"]) == 2
    assert {d["diagnostiqueur_id"] for d in apres["diagnostics"]} == {jeu["cible"]}
    assert session.get(m.Diagnostiqueur, jeu["cible"]).nom_operateur == "Jeanne Test"
    fusion = session.get(m.Fusion, res["fusion_id"])
    assert fusion is not None and fusion.entite == "diagnostiqueur"
    assert detecter_doublons(session) == []

    annuler_fusion(session, res["fusion_id"], "admin")
    session.commit()
    assert dump(session) == avant


def test_fusion_refuse_source_egale_cible_ou_inconnue(session: Session, jeu):
    with pytest.raises(ValueError):
        fusionner_diagnostiqueurs(session, jeu["cible"], jeu["cible"], "admin", confirme=True)
    with pytest.raises(ValueError):
        fusionner_diagnostiqueurs(session, 9999, jeu["cible"], "admin", confirme=True)


def test_doublons_de_demo_deterministes(session: Session):
    bien = m.Bien(
        adresse="2 rue Test",
        adresse_normalisee="2 rue test",
        code_postal="99001",
        ville="Valbrune",
        cle_identite="bien-2",
    )
    session.add(bien)
    session.flush()
    for i in range(1, 4):
        dq = _dq(session, f"Cabinet {i}", f"FIC-{i}")
        _diag(session, dq, bien, 10 * i)
        _diag(session, dq, bien, 10 * i + 1, type_="PLOMB")
    assert ajouter_doublons_diagnostiqueurs(session, nb=2) == 2
    groupes = detecter_doublons(session)
    assert [g.membres[0].numero_certification for g in groupes] == ["FIC-1", "FIC-2"]
    assert ajouter_doublons_diagnostiqueurs(session, nb=2) == 0  # idempotent
