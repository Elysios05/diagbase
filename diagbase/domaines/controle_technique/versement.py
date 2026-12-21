"""Pipeline: writes one roadworthiness test into the tables of the domain.

Identity keys: a vehicle by its normalised VIN (``vehicules.cle_identite``), a centre by its
normalised agreement number, a test by (vehicle, type, date). Filing the same test again
updates it (its defects are rewritten), never duplicates it. A mileage that contradicts a test
already filed for the same vehicle is refused (``VersementError``, the report goes to ERROR):
the quality checks block it first, and even a forced validation never files it.

The mileage is stored in km; the validity date is computed here by the written rule
(:func:`types.date_validite`), never guessed. Import rule (tests/chef/test_domaines.py): only
leaf modules here, never a service.
"""

from __future__ import annotations

from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from diagbase import models as m
from diagbase.domaines.controle_technique.controle import filed_mileage_conflict
from diagbase.domaines.controle_technique.modeles import (
    CentreControle,
    ControleTechnique,
    Defaillance,
    Vehicule,
)
from diagbase.domaines.controle_technique.schemas import ExtractionControleBase
from diagbase.domaines.controle_technique.types import date_validite
from diagbase.extraction.champs import Mesure
from diagbase.normalisation import normalize_key
from diagbase.pipeline.domaine import CommitSpec
from diagbase.unites import UnknownUnit, to_canonical

KIND = "distance"
VERDICT_JOURNAL = {
    "FAVORABLE": "favorable",
    "DEFAVORABLE_MAJEURE": "défavorable, défaillance majeure",
    "DEFAVORABLE_CRITIQUE": "défavorable, défaillance critique",
}


class VersementError(RuntimeError):
    pass


def _km(mesure: Mesure | None) -> float | None:
    if mesure is None or mesure.valeur is None:
        return None
    try:
        return to_canonical(mesure.valeur, mesure.unite, KIND)[0]
    except UnknownUnit as exc:
        raise VersementError(str(exc)) from exc


def upsert_vehicule(session: Session, ex: ExtractionControleBase) -> Vehicule:
    v = ex.vehicule
    if not v.vin:
        raise VersementError("VIN du véhicule absent")
    cle = normalize_key(v.vin)
    row = session.scalar(select(Vehicule).where(Vehicule.cle_identite == cle))
    if row is None:
        row = Vehicule(cle_identite=cle, vin=v.vin)
        session.add(row)
    for attr in (
        "immatriculation",
        "marque",
        "modele",
        "categorie",
        "energie",
        "date_premiere_immatriculation",
    ):
        value = getattr(v, attr)
        if value:
            setattr(row, attr, value)
    session.flush()
    return row


def upsert_centre(session: Session, ex: ExtractionControleBase) -> CentreControle:
    c = ex.centre
    if not c.numero_agrement:
        raise VersementError("n° d'agrément du centre absent")
    cle = normalize_key(c.numero_agrement)
    row = session.scalar(select(CentreControle).where(CentreControle.cle_identite == cle))
    if row is None:
        row = CentreControle(cle_identite=cle, numero_agrement=c.numero_agrement, raison_sociale="")
        session.add(row)
    for attr in ("raison_sociale", "adresse", "ville"):
        value = getattr(c, attr)
        if value:
            setattr(row, attr, value)
    session.flush()
    return row


def commit_extraction(
    session: Session, rapport: m.Rapport, ex: ExtractionControleBase
) -> ControleTechnique:
    """Write ``ex`` into vehicules / centres_controle / controles_techniques / defaillances.
    The caller commits."""
    if ex.date_controle is None:
        raise VersementError("date du contrôle absente")
    type_code = str(ex.type_diagnostic)  # type: ignore[attr-defined]
    km = _km(ex.vehicule.kilometrage)
    if km is not None and ex.vehicule.vin:
        conflict = filed_mileage_conflict(
            session, normalize_key(ex.vehicule.vin), ex.date_controle, km, type_code
        )
        if conflict is not None:
            raise VersementError(
                f"kilométrage {km:g} km incohérent avec le contrôle versé du "
                f"{conflict.date_controle} ({conflict.kilometrage:g} km) : refusé"
            )
    vehicule = upsert_vehicule(session, ex)
    centre = upsert_centre(session, ex)
    row = session.scalar(
        select(ControleTechnique).where(
            ControleTechnique.vehicule_id == vehicule.id,
            ControleTechnique.type_diagnostic == type_code,
            ControleTechnique.date_controle == ex.date_controle,
        )
    )
    if row is None:
        row = ControleTechnique(
            vehicule_id=vehicule.id, type_diagnostic=type_code, date_controle=ex.date_controle
        )
        session.add(row)
    verdict = ex.resultat.verdict
    row.rapport_id = rapport.id
    row.centre_id = centre.id
    row.resultat = verdict
    row.date_limite_contre_visite = ex.date_limite_contre_visite
    row.controle_initial = ex.controle_initial
    row.date_validite = date_validite(type_code, verdict, ex.date_controle, ex.controle_initial)
    row.kilometrage = km
    row.immatriculation = ex.vehicule.immatriculation
    row.controleur = ex.centre.controleur
    row.numero_agrement_controleur = ex.centre.numero_agrement_controleur
    row.synthese = ex.synthese
    row.niveau_confiance = ex.niveau_confiance
    row.extrait_justificatif = ex.extrait_justificatif
    row.defaillances = [
        Defaillance(
            position=i,
            code=df.code,
            libelle=df.libelle,
            gravite=df.gravite,
            localisation=df.localisation,
        )
        for i, df in enumerate(ex.resultat.defaillances, start=1)
    ]
    session.flush()
    return row


def commit(session: Session, rapport: m.Rapport, ex: BaseModel) -> str:
    """``CommitSpec.commit``: file ``ex`` and return the journal line."""
    if not isinstance(ex, ExtractionControleBase):
        raise TypeError(f"extraction étrangère au domaine controle_technique : {type(ex).__name__}")
    row = commit_extraction(session, rapport, ex)
    nature = "contre-visite" if row.type_diagnostic == "CT_CONTRE_VISITE" else "contrôle technique"
    resultat = VERDICT_JOURNAL.get(row.resultat or "", "résultat inconnu")
    return f"{nature} n° {row.id} versé ({row.immatriculation or row.vehicule.vin}, {resultat})"


COMMIT = CommitSpec(commit=commit)
