"""Commit of a lease: monthly rent and end of lease computed when filing, identity key
(landlord, dwelling, effective date), re-filing updates (docs/domaines.md §3.2)."""

from __future__ import annotations

import uuid
from datetime import date

import pytest
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from diagbase import models as m
from diagbase.domaines.baux import versement
from diagbase.domaines.baux.modeles import Bail, Bailleur, LocataireBail
from tests.domaines.baux.aides import extraction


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


def test_versement_d_un_bail_vide(session: Session):
    line = versement.commit(session, _rapport(session), extraction())
    b = session.scalars(select(Bail)).one()
    assert line == f"bail n° {b.id} versé (effet le 2026-03-01)"
    assert (b.loyer_hc, b.charges, b.depot_garantie) == (650.0, 40.0, 650.0)
    assert b.duree_mois == 36 and b.date_fin == date(2029, 3, 1)
    assert b.surface == 50.0 and b.modalite_charges == "PROVISION"
    assert b.bailleur.nom == "SCI des Tilleuls"
    assert [loc.nom for loc in b.locataires] == ["Mme Ondine Calvérac", "M. Basile Morvaneau"]


def test_loyer_annuel_ramene_au_mois_et_duree_en_mois(session: Session):
    versement.commit(
        session,
        _rapport(session),
        extraction(
            "BAIL_MEUBLE",
            loyer_hc={"valeur": 7800.0, "unite": "€/an"},
            duree={"valeur": 12, "unite": "mois"},
            date_effet="2026-01-31",
        ),
    )
    b = session.scalars(select(Bail)).one()
    assert b.loyer_hc == 650.0 and b.duree_mois == 12
    assert b.date_fin == date(2027, 1, 31)


@pytest.mark.parametrize(
    ("start", "months", "end"),
    [
        (date(2026, 3, 1), 36, date(2029, 3, 1)),
        (date(2026, 1, 31), 1, date(2026, 2, 28)),
        (date(2027, 11, 30), 3, date(2028, 2, 29)),
        (date(2026, 12, 15), 12, date(2027, 12, 15)),
    ],
)
def test_ajout_de_mois(start: date, months: int, end: date):
    assert versement.add_months(start, months) == end


def test_reversement_met_a_jour_sans_doublon(session: Session):
    versement.commit(session, _rapport(session, "a.pdf"), extraction())
    r2 = _rapport(session, "b.pdf")
    logement = extraction().logement.model_dump(mode="json")
    logement["adresse"] = "12, r. des Glycinettes"  # same dwelling, written differently
    versement.commit(
        session,
        r2,
        extraction(logement=logement, locataires=[{"nom": "Mme Ondine Calvérac"}]),
    )
    b = session.scalars(select(Bail)).one()
    assert b.rapport_id == r2.id
    assert [loc.nom for loc in b.locataires] == ["Mme Ondine Calvérac"]
    assert _count(session, LocataireBail) == 1
    assert _count(session, Bailleur) == 1


def test_autre_date_d_effet_autre_bail(session: Session):
    versement.commit(session, _rapport(session, "a.pdf"), extraction())
    versement.commit(
        session,
        _rapport(session, "b.pdf"),
        extraction(date_signature="2029-02-10", date_effet="2029-03-01"),
    )
    assert _count(session, Bail) == 2


def test_identite_ou_valeur_absente_refusee(session: Session):
    with pytest.raises(versement.VersementError, match="identifiant"):
        versement.commit(session, _rapport(session), extraction(bailleur={"nom": "X"}))
    with pytest.raises(versement.VersementError, match="adresse"):
        versement.commit(session, _rapport(session), extraction(logement={}))
    with pytest.raises(versement.VersementError, match="effet"):
        versement.commit(session, _rapport(session), extraction(date_effet=None))
    with pytest.raises(versement.VersementError, match="loyer"):
        versement.commit(session, _rapport(session), extraction(loyer_hc=None))
    with pytest.raises(versement.VersementError, match="durée"):
        versement.commit(session, _rapport(session), extraction(duree=None))
    with pytest.raises(versement.VersementError, match="mois entiers"):
        versement.commit(
            session, _rapport(session), extraction(duree={"valeur": 2.5, "unite": "mois"})
        )
    with pytest.raises(versement.VersementError, match="unité"):
        versement.commit(
            session, _rapport(session), extraction(loyer_hc={"valeur": 1, "unite": "$"})
        )


def test_modele_etranger_refuse():
    class Autre(BaseModel):
        pass

    with pytest.raises(TypeError):
        versement.commit(None, None, Autre())  # type: ignore[arg-type]
