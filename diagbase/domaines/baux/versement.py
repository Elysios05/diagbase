"""Pipeline: writes one residential lease into the lease tables.

Identity keys: a landlord by its normalised identifier (``bailleurs.cle_identite``), a lease by
(landlord, dwelling, effective date), the dwelling being its normalised address, postal code
and lot (``normalisation.cle_identite_bien``). Filing the same lease again updates it (its
tenants are rewritten), never duplicates it.

Computed here, from what the document writes (docs/domaines.md §3.2): the rent and the charges
brought to euros per month (« 7 800 €/an » -> 650 €/mois), the term in months (« 3 ans » ->
36), and the end of the lease = effective date + term. Import rule (tests/chef/test_domaines.py):
only leaf modules here, never a service.
"""

from __future__ import annotations

import calendar
from datetime import date

from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from diagbase import models as m
from diagbase.domaines.baux.modeles import Bail, Bailleur, LocataireBail
from diagbase.domaines.baux.schemas import ExtractionBailBase
from diagbase.extraction.champs import Mesure
from diagbase.normalisation import cle_identite_bien, normalize_key
from diagbase.pipeline.domaine import CommitSpec
from diagbase.unites import UnknownUnit, to_canonical

# Unit kinds declared by the domain's quality spec (controle.UNITS).
LOYER = "loyer_bail"
MONTANT = "montant_bail"
DUREE = "duree_bail"
SURFACE = "surface_bail"


class VersementError(RuntimeError):
    pass


def _canonical(mesure: Mesure | None, kind: str) -> float | None:
    if mesure is None or mesure.valeur is None:
        return None
    try:
        return to_canonical(mesure.valeur, mesure.unite, kind)[0]
    except UnknownUnit as exc:
        raise VersementError(str(exc)) from exc


def add_months(start: date, months: int) -> date:
    """``start`` plus ``months`` calendar months; the day is clamped to the end of the month
    (31 January + 1 month = 28 or 29 February)."""
    index = start.month - 1 + months
    year, month = start.year + index // 12, index % 12 + 1
    return date(year, month, min(start.day, calendar.monthrange(year, month)[1]))


def duree_en_mois(ex: ExtractionBailBase) -> int:
    mois = _canonical(ex.duree, DUREE)
    if mois is None:
        raise VersementError("durée du bail absente")
    if mois <= 0 or abs(mois - round(mois)) > 1e-6:
        raise VersementError(f"durée du bail non exprimable en mois entiers : {mois:g}")
    return round(mois)


def upsert_bailleur(session: Session, ex: ExtractionBailBase) -> Bailleur:
    b = ex.bailleur
    if not b.identifiant:
        raise VersementError("identifiant du bailleur absent")
    cle = normalize_key(b.identifiant)
    row = session.scalar(select(Bailleur).where(Bailleur.cle_identite == cle))
    if row is None:
        row = Bailleur(cle_identite=cle, identifiant=b.identifiant, nom=b.nom or "")
        session.add(row)
    if b.nom:
        row.nom = b.nom
    if b.adresse:
        row.adresse = b.adresse
    session.flush()
    return row


def commit_extraction(session: Session, rapport: m.Rapport, ex: ExtractionBailBase) -> Bail:
    """Write ``ex`` into bailleurs / baux / locataires_bail. The caller commits."""
    lg = ex.logement
    if not lg.adresse:
        raise VersementError("adresse du logement absente")
    if ex.date_effet is None:
        raise VersementError("date de prise d'effet absente")
    loyer = _canonical(ex.loyer_hc, LOYER)
    if loyer is None:
        raise VersementError("loyer hors charges absent")
    mois = duree_en_mois(ex)
    bailleur = upsert_bailleur(session, ex)
    cle = cle_identite_bien(lg.adresse, lg.code_postal, lg.lot)
    row = session.scalar(
        select(Bail).where(
            Bail.bailleur_id == bailleur.id,
            Bail.cle_logement == cle,
            Bail.date_effet == ex.date_effet,
        )
    )
    if row is None:
        row = Bail(bailleur_id=bailleur.id, cle_logement=cle, date_effet=ex.date_effet)
        session.add(row)
    row.rapport_id = rapport.id
    row.type_diagnostic = str(ex.type_diagnostic)  # type: ignore[attr-defined]
    row.adresse = lg.adresse
    row.code_postal = lg.code_postal
    row.ville = lg.ville
    row.type_logement = lg.type
    row.surface = _canonical(lg.surface, SURFACE)
    row.nb_pieces = lg.nb_pieces
    row.lot = lg.lot
    row.date_signature = ex.date_signature
    row.duree_mois = mois
    row.date_fin = add_months(ex.date_effet, mois)
    row.loyer_hc = loyer
    row.charges = _canonical(ex.charges, LOYER)
    row.modalite_charges = ex.modalite_charges
    row.depot_garantie = _canonical(ex.depot_garantie, MONTANT)
    row.indice_reference = ex.indice_reference
    row.synthese = ex.synthese
    row.niveau_confiance = ex.niveau_confiance
    row.extrait_justificatif = ex.extrait_justificatif
    row.locataires = [
        LocataireBail(position=i, nom=loc.nom)
        for i, loc in enumerate((x for x in ex.locataires if x.nom), start=1)
    ]
    session.flush()
    return row


def commit(session: Session, rapport: m.Rapport, ex: BaseModel) -> str:
    """``CommitSpec.commit``: file ``ex`` and return the journal line."""
    if not isinstance(ex, ExtractionBailBase):
        raise TypeError(f"extraction étrangère au domaine baux : {type(ex).__name__}")
    row = commit_extraction(session, rapport, ex)
    return f"bail n° {row.id} versé (effet le {row.date_effet.isoformat()})"


COMMIT = CommitSpec(commit=commit)
