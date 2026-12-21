"""Commit of a roadworthiness test: identity keys, validity computed by the written rule,
re-filing updates, a contradicting mileage is refused (docs/domaines.md §3.2)."""

from __future__ import annotations

import uuid
from datetime import date

import pytest
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from diagbase import models as m
from diagbase.domaines.controle_technique import versement
from diagbase.domaines.controle_technique.modeles import (
    CentreControle,
    ControleTechnique,
    Defaillance,
    Vehicule,
)
from tests.domaines.controle_technique.aides import (
    as_extraction,
    extraction,
    favorable,
    with_centre,
    with_vehicle,
)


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


def test_versement_d_un_controle_defavorable(session: Session):
    line = versement.commit(session, _rapport(session), extraction())
    c = session.scalars(select(ControleTechnique)).one()
    assert line == (
        f"contrôle technique n° {c.id} versé (ZU-389-FJ, défavorable, défaillance majeure)"
    )
    assert c.resultat == "DEFAVORABLE_MAJEURE" and c.kilometrage == 84512
    assert c.date_validite == date(2026, 5, 2)  # re-test within 2 months
    assert c.vehicule.marque == "Aurévia" and c.centre.raison_sociale.startswith("Contrôle Auto")
    assert [(d.code, d.gravite, d.localisation) for d in c.defaillances] == [
        ("D02", "MAJEURE", "Arrière gauche"),
        ("D09", "MINEURE", None),
    ]


def test_contre_visite_favorable_valide_24_mois_apres_le_controle_initial(session: Session):
    line = versement.commit(
        session,
        _rapport(session),
        as_extraction(favorable("CT_CONTRE_VISITE", date_controle="2026-03-20")),
    )
    c = session.scalars(select(ControleTechnique)).one()
    assert line.startswith("contre-visite n° ") and line.endswith("favorable)")
    assert c.controle_initial == date(2026, 1, 15)
    assert c.date_validite == date(2028, 1, 15)


def test_validite_inconnue_jamais_devinee(session: Session):
    p = favorable("CT_CONTRE_VISITE", controle_initial=None)
    versement.commit(session, _rapport(session), as_extraction(p))
    assert session.scalars(select(ControleTechnique)).one().date_validite is None


def test_kilometrage_en_miles_converti(session: Session):
    versement.commit(
        session,
        _rapport(session),
        extraction(vehicule=with_vehicle(kilometrage={"valeur": 1000, "unite": "mi"})),
    )
    assert session.scalars(select(ControleTechnique)).one().kilometrage == 1609.344


def test_reversement_met_a_jour_sans_doublon(session: Session):
    versement.commit(session, _rapport(session, "a.pdf"), extraction())
    r2 = _rapport(session, "b.pdf")
    versement.commit(session, r2, extraction(centre=with_centre(controleur="Maëlle Ostrand")))
    c = session.scalars(select(ControleTechnique)).one()
    assert c.rapport_id == r2.id and c.controleur == "Maëlle Ostrand"
    assert _count(session, Defaillance) == 2
    assert _count(session, Vehicule) == _count(session, CentreControle) == 1
    # Another test of the same vehicle: same vehicle row, a new test row.
    versement.commit(
        session,
        _rapport(session, "c.pdf"),
        as_extraction(
            favorable(
                "CT_CONTRE_VISITE",
                date_controle="2026-03-20",
                controle_initial="2026-03-02",
                vehicule=with_vehicle(kilometrage={"valeur": 84700, "unite": "km"}),
            )
        ),
    )
    assert _count(session, ControleTechnique) == 2 and _count(session, Vehicule) == 1


def test_kilometrage_en_baisse_refuse(session: Session):
    versement.commit(session, _rapport(session, "a.pdf"), extraction())
    moins = favorable(
        date_controle="2026-06-01",
        vehicule=with_vehicle(kilometrage={"valeur": 80000, "unite": "km"}),
    )
    with pytest.raises(versement.VersementError, match="incohérent"):
        versement.commit(session, _rapport(session, "b.pdf"), as_extraction(moins))
    assert _count(session, ControleTechnique) == 1


def test_identite_absente_refusee(session: Session):
    with pytest.raises(versement.VersementError, match="date"):
        versement.commit(session, _rapport(session), extraction(date_controle=None))
    with pytest.raises(versement.VersementError, match="VIN"):
        versement.commit(session, _rapport(session), extraction(vehicule=with_vehicle(vin=None)))
    with pytest.raises(versement.VersementError, match="agrément"):
        versement.commit(
            session, _rapport(session), extraction(centre=with_centre(numero_agrement=None))
        )
    with pytest.raises(versement.VersementError, match="unité"):
        versement.commit(
            session,
            _rapport(session),
            extraction(vehicule=with_vehicle(kilometrage={"valeur": 1, "unite": "verstes"})),
        )


def test_modele_etranger_refuse():
    class Autre(BaseModel):
        pass

    with pytest.raises(TypeError):
        versement.commit(None, None, Autre())  # type: ignore[arg-type]
