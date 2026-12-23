"""Figures of the home page (issue #231): activity day by day and indicator of a domain.

Everything comes from aggregated queries, a fixed number of them whatever the number of
reports. The days are UTC days, like every date of the database.
"""

from __future__ import annotations

from datetime import date, datetime, time, timedelta
from typing import Any

from pydantic import BaseModel, ConfigDict
from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from diagbase import models as m
from diagbase.domaines.baux.tableau import TABLEAU as BAUX
from diagbase.domaines.controle_technique.tableau import TABLEAU as CONTROLE_TECHNIQUE
from diagbase.domaines.factures.tableau import TABLEAU as FACTURES
from diagbase.domaines.immobilier.tableau import TABLEAU as IMMOBILIER
from diagbase.models import Statut, utcnow
from diagbase.tableau_domaine import Apercu, TableauSpec, Unite

# Written by hand, like the registry of the domains (a test checks that none is missing).
TABLEAUX: dict[str, TableauSpec] = {
    "immobilier": IMMOBILIER,
    "factures": FACTURES,
    "baux": BAUX,
    "controle_technique": CONTROLE_TECHNIQUE,
}

NB_JOURS = 30


class JourActivite(BaseModel):
    """One day. ``None`` = the journal no longer covers that day (purged), which is not zero."""

    jour: date
    deposes: int
    verses: int | None
    en_revue: int | None  # reports waiting for a review at the end of the day


class LigneIndicateur(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    code: str
    libelle: str
    valeur: float | None  # None = unknown, never zero
    nombre: int  # filed documents behind the value


class IndicateurDomaine(BaseModel):
    """The domain's own indicator, computed from its **filed** documents only."""

    model_config = ConfigDict(from_attributes=True)

    titre: str
    unite: Unite
    document: str
    documents: str
    nb_documents: int
    sans_valeur: int  # filed documents whose value is missing (left out, not counted as zero)
    lignes: list[LigneIndicateur]
    lignes_masquees: int
    chiffre: float | None
    chiffre_libelle: str | None
    en_revue: int = 0  # documents of the same types still in review: not verified, not counted


def activite_par_jour(session: Session, domaine: str | None = None) -> list[JourActivite]:
    """The last ``NB_JOURS`` days, oldest first, empty days included."""
    du_domaine = [m.Rapport.domaine == domaine] if domaine else []
    aujourdhui = utcnow().date()
    jours = [aujourdhui - timedelta(days=n) for n in range(NB_JOURS)]  # most recent first
    debut = datetime.combine(jours[-1], time.min)

    # DATE() gives a date on PostgreSQL and a string on SQLite: compared as text.
    jour_depot = func.date(m.Rapport.depose_le)
    deposes = {
        str(jour): n
        for jour, n in session.execute(
            select(jour_depot, func.count())
            .where(m.Rapport.depose_le >= debut, *du_domaine)
            .group_by(jour_depot)
        ).all()
    }

    # The journal keeps every change of state: filed, into review, out of review.
    revue = Statut.REVIEW_REQUIRED.value
    jour_journal = func.date(m.Journal.horodatage)
    mouvements = {
        str(jour): (verses, entrees - sorties)
        for jour, verses, entrees, sorties in session.execute(
            select(
                jour_journal,
                func.sum(case((m.Journal.etat_apres == Statut.COMMITTED.value, 1), else_=0)),
                func.sum(case((m.Journal.etat_apres == revue, 1), else_=0)),
                func.sum(case((m.Journal.etat_avant == revue, 1), else_=0)),
            )
            .join(m.Rapport, m.Rapport.id == m.Journal.rapport_id)
            .where(m.Journal.horodatage >= debut, *du_domaine)
            .group_by(jour_journal)
        ).all()
    }

    dernier_inconnu = _dernier_jour_inconnu(session, du_domaine)
    # Number in review today, then back in time: each day's movements are undone.
    en_revue = session.scalar(
        select(func.count()).select_from(m.Rapport).where(m.Rapport.statut == revue, *du_domaine)
    )
    stock = int(en_revue or 0)
    activite = []
    for jour in jours:
        verses, solde = mouvements.get(jour.isoformat(), (0, 0))
        connu = dernier_inconnu is None or jour > dernier_inconnu
        activite.append(
            JourActivite(
                jour=jour,
                deposes=deposes.get(jour.isoformat(), 0),
                verses=verses if connu else None,
                en_revue=stock if connu else None,
            )
        )
        stock -= solde
    return activite[::-1]


def _dernier_jour_inconnu(session: Session, du_domaine: list[Any]) -> date | None:
    """Last day the journal does not fully cover, ``None`` when it covers everything.

    ``diagbase purge-journal`` deletes old entries: reports deposited before the first entry
    left mean that something is missing up to that day."""
    premier_depot = session.scalar(select(func.min(m.Rapport.depose_le)).where(*du_domaine))
    if premier_depot is None:
        return None
    premiere_entree = session.scalar(
        select(m.Journal.horodatage)
        .where(m.Journal.evenement.in_(("depot", "transition")))
        .order_by(m.Journal.horodatage)
        .limit(1)
    )
    if premiere_entree is None:
        return utcnow().date()
    if premier_depot.date() < premiere_entree.date():
        return premiere_entree.date()
    return None


def indicateur_du_domaine(session: Session, domaine: str | None) -> IndicateurDomaine | None:
    """The indicator of ``domaine``; none for « Tous » (nothing common to compare)."""
    if domaine is None:
        return None
    spec = TABLEAUX[domaine]
    indicateur = IndicateurDomaine.model_validate(spec.indicateur(session))
    indicateur.en_revue = (
        session.scalar(
            select(func.count())
            .select_from(m.Rapport)
            .where(
                m.Rapport.statut == Statut.REVIEW_REQUIRED.value,
                m.Rapport.domaine == domaine,
                m.Rapport.type_detecte.in_(spec.types),
            )
        )
        or 0
    )
    return indicateur


def apercu_du_rapport(rapport: m.Rapport) -> Apercu:
    """Supplier and amount read in a report, when its domain has them."""
    spec = TABLEAUX.get(rapport.domaine or "")
    if spec is None or spec.apercu is None or not rapport.json_extrait:
        return Apercu()
    return spec.apercu(rapport.json_extrait)
