"""Commit of an invoice: identity key (supplier, number), re-filing updates, never overwrites
another amount (docs/domaines.md §3.2)."""

from __future__ import annotations

import uuid

import pytest
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from diagbase import models as m
from diagbase.domaines.factures import versement
from diagbase.domaines.factures.modeles import Facture, Fournisseur, LigneFacture
from tests.domaines.factures.aides import extraction


def _rapport(session: Session, nom: str = "a.pdf") -> m.Rapport:
    r = m.Rapport(
        fichier_source=nom,
        chemin_stockage=f"/tmp/{nom}",
        empreinte_sha256=uuid.uuid4().hex * 2,
        depose_par="test",
        statut=m.Statut.VALIDATED.value,
    )
    session.add(r)
    session.flush()
    return r


def _count(session: Session, model: type) -> int:
    return session.scalar(select(func.count()).select_from(model)) or 0


def test_versement_d_une_facture(session: Session):
    line = versement.commit(session, _rapport(session), extraction())
    f = session.scalars(select(Facture)).one()
    assert line == f"facture n° {f.id} versée (PV-F2026-0001)"
    assert (f.total_ht, f.total_tva, f.total_ttc) == (55.0, 11.0, 66.0)
    assert f.fournisseur.raison_sociale == "Papeterie Ventelune"
    assert [ln.code for ln in f.lignes] == ["L01", "L02"]
    assert f.lignes[0].montant_ht == 45.0 and f.lignes[0].taux_tva == 20


def test_avoir_garde_ses_montants_negatifs_et_l_origine(session: Session):
    line = versement.commit(session, _rapport(session), extraction("AVOIR", numero="PV-AV1"))
    f = session.scalars(select(Facture)).one()
    assert line.startswith("avoir n° ")
    assert f.total_ttc == -66.0 and f.facture_origine == "PV-F2026-0000"
    assert f.lignes[1].montant_ht == -10.0


def test_montants_convertis_en_euros(session: Session):
    versement.commit(
        session, _rapport(session), extraction(total_ttc={"valeur": 0.066, "unite": "k€"})
    )
    assert session.scalars(select(Facture)).one().total_ttc == 66.0


def test_reversement_met_a_jour_sans_doublon(session: Session):
    versement.commit(session, _rapport(session, "a.pdf"), extraction())
    r2 = _rapport(session, "b.pdf")
    lignes = extraction().model_dump(mode="json")["lignes"]
    lignes[1]["designation"] = "Classeurs (corrigé)"
    versement.commit(session, r2, extraction(lignes=lignes, date_echeance="2026-04-15"))
    f = session.scalars(select(Facture)).one()
    assert f.rapport_id == r2.id
    assert f.date_echeance.isoformat() == "2026-04-15"
    assert [ln.designation for ln in f.lignes][1] == "Classeurs (corrigé)"
    assert _count(session, LigneFacture) == 2
    assert _count(session, Fournisseur) == 1


def test_meme_numero_autre_montant_refuse(session: Session):
    versement.commit(session, _rapport(session, "a.pdf"), extraction())
    with pytest.raises(versement.VersementError, match="autre montant"):
        versement.commit(
            session, _rapport(session, "b.pdf"), extraction(total_ttc={"valeur": 70, "unite": "€"})
        )
    assert session.scalars(select(Facture)).one().total_ttc == 66.0


def test_identite_absente_refusee(session: Session):
    with pytest.raises(versement.VersementError, match="numéro"):
        versement.commit(session, _rapport(session), extraction(numero=None))
    with pytest.raises(versement.VersementError, match="identifiant"):
        versement.commit(session, _rapport(session), extraction(fournisseur={}))
    with pytest.raises(versement.VersementError, match="unité"):
        versement.commit(
            session, _rapport(session), extraction(total_ttc={"valeur": 1, "unite": "$"})
        )


def test_modele_etranger_refuse():
    class Autre(BaseModel):
        pass

    with pytest.raises(TypeError):
        versement.commit(None, None, Autre())  # type: ignore[arg-type]
