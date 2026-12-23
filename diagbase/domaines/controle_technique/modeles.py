"""Données: ORM tables of the vehicle roadworthiness tests (docs/domaines.md §2.4, option B).

- ``vehicules``: the vehicles met in filed tests, one row per VIN (normalised);
- ``centres_controle``: the test centres met in filed tests, one row per agreement number;
- ``ref_centres_controle``: the reference registry of the centres (CSV), with the end date of
  their agreement, checked by the quality engine;
- ``controles_techniques``: one row per filed test, identity key (vehicle, type, date):
  re-filing the same document updates it, never duplicates it;
- ``defaillances``: the defects listed by a filed test.

The mileage is stored in kilometres (canonical unit); the validity date is computed when the
test is filed (``types.date_validite``). The migration ``0015_controle_technique`` creates
exactly these tables.
"""

from __future__ import annotations

from datetime import date, datetime

from sqlalchemy import (
    CheckConstraint,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from diagbase.db import Base
from diagbase.models import CHECK_CONFIANCE, ProvenanceReference, utcnow


class Vehicule(Base):
    __tablename__ = "vehicules"

    id: Mapped[int] = mapped_column(primary_key=True)
    # Normalised VIN (normalize_key): the identity of a vehicle.
    cle_identite: Mapped[str] = mapped_column(String(40), unique=True)
    vin: Mapped[str] = mapped_column(String(40))
    immatriculation: Mapped[str | None] = mapped_column(String(20))
    marque: Mapped[str | None] = mapped_column(String(80))
    modele: Mapped[str | None] = mapped_column(String(120))
    categorie: Mapped[str | None] = mapped_column(String(20))
    energie: Mapped[str | None] = mapped_column(String(40))
    date_premiere_immatriculation: Mapped[date | None] = mapped_column(Date)


class CentreControle(Base):
    __tablename__ = "centres_controle"

    id: Mapped[int] = mapped_column(primary_key=True)
    # Normalised agreement number (normalize_key): the identity of a centre.
    cle_identite: Mapped[str] = mapped_column(String(40), unique=True)
    numero_agrement: Mapped[str] = mapped_column(String(40))
    raison_sociale: Mapped[str] = mapped_column(String(200))
    adresse: Mapped[str | None] = mapped_column(String(300))
    ville: Mapped[str | None] = mapped_column(String(120))


class RefCentreControle(ProvenanceReference, Base):
    """Reference registry of the test centres (demo CSV ``centres_controle.csv``)."""

    __tablename__ = "ref_centres_controle"

    id: Mapped[int] = mapped_column(primary_key=True)
    numero_agrement: Mapped[str] = mapped_column(String(40), unique=True)
    raison_sociale: Mapped[str] = mapped_column(String(200))
    adresse: Mapped[str | None] = mapped_column(String(300))
    ville: Mapped[str | None] = mapped_column(String(120))
    agrement_fin: Mapped[date | None] = mapped_column(Date)  # None: agreement still valid


class ControleTechnique(Base):
    __tablename__ = "controles_techniques"
    __table_args__ = (
        # Identity key: one test of a given type per vehicle and day.
        UniqueConstraint(
            "vehicule_id", "type_diagnostic", "date_controle", name="uq_controles_identite"
        ),
        CheckConstraint(CHECK_CONFIANCE, name="niveau_confiance"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    rapport_id: Mapped[int] = mapped_column(ForeignKey("rapports.id"), index=True)
    vehicule_id: Mapped[int] = mapped_column(ForeignKey("vehicules.id"), index=True)
    centre_id: Mapped[int] = mapped_column(ForeignKey("centres_controle.id"), index=True)
    type_diagnostic: Mapped[str] = mapped_column(ForeignKey("types_diagnostic.code"))
    date_controle: Mapped[date] = mapped_column(Date)
    resultat: Mapped[str | None] = mapped_column(String(40))
    date_limite_contre_visite: Mapped[date | None] = mapped_column(Date)
    controle_initial: Mapped[date | None] = mapped_column(Date)
    date_validite: Mapped[date | None] = mapped_column(Date)
    kilometrage: Mapped[float | None] = mapped_column(Float)
    immatriculation: Mapped[str | None] = mapped_column(String(20))  # as printed on this test
    controleur: Mapped[str | None] = mapped_column(String(120))
    numero_agrement_controleur: Mapped[str | None] = mapped_column(String(40))
    synthese: Mapped[str | None] = mapped_column(Text)
    niveau_confiance: Mapped[float | None] = mapped_column(Float)
    extrait_justificatif: Mapped[str | None] = mapped_column(Text)
    maj_le: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)

    vehicule: Mapped[Vehicule] = relationship()
    centre: Mapped[CentreControle] = relationship()
    defaillances: Mapped[list[Defaillance]] = relationship(
        back_populates="controle", cascade="all, delete-orphan", order_by="Defaillance.position"
    )


class Defaillance(Base):
    __tablename__ = "defaillances"
    # Defects are numbered from 1 in the order of the document (versement).
    __table_args__ = (CheckConstraint("position >= 1", name="position"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    controle_id: Mapped[int] = mapped_column(
        ForeignKey("controles_techniques.id", ondelete="CASCADE"), index=True
    )
    position: Mapped[int] = mapped_column(Integer)
    code: Mapped[str | None] = mapped_column(String(16))
    libelle: Mapped[str | None] = mapped_column(String(300))
    gravite: Mapped[str | None] = mapped_column(String(16))
    localisation: Mapped[str | None] = mapped_column(String(120))

    controle: Mapped[ControleTechnique] = relationship(back_populates="defaillances")
