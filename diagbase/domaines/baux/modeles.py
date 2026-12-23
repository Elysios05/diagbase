"""Données: ORM tables of the residential leases (docs/domaines.md §2.4, option B).

- ``bailleurs``: the landlords met in filed leases, one row per identifier;
- ``ref_bailleurs``: the reference registry (CSV), checked by the quality engine;
- ``baux``: one row per filed lease, identity key (landlord, dwelling, effective date):
  re-filing the same lease updates it, never duplicates it;
- ``locataires_bail``: the tenants of a filed lease.

The rent and the charges are stored in euros per month, the deposit in euros, the term in
months; the end of the lease (``date_fin``) is computed when filing (effective date + term).
The migration ``0014_baux`` creates exactly these tables.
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


class Bailleur(Base):
    __tablename__ = "bailleurs"

    id: Mapped[int] = mapped_column(primary_key=True)
    # Normalised identifier (normalize_key): the identity of a landlord.
    cle_identite: Mapped[str] = mapped_column(String(80), unique=True)
    identifiant: Mapped[str] = mapped_column(String(80))
    nom: Mapped[str] = mapped_column(String(200))
    adresse: Mapped[str | None] = mapped_column(String(300))


class RefBailleur(ProvenanceReference, Base):
    """Reference registry of the landlords (demo CSV ``bailleurs.csv``)."""

    __tablename__ = "ref_bailleurs"

    id: Mapped[int] = mapped_column(primary_key=True)
    identifiant: Mapped[str] = mapped_column(String(80), unique=True)
    nom: Mapped[str] = mapped_column(String(200))
    adresse: Mapped[str | None] = mapped_column(String(300))


class Bail(Base):
    __tablename__ = "baux"
    __table_args__ = (
        # Identity key: one lease per landlord, dwelling and effective date.
        UniqueConstraint("bailleur_id", "cle_logement", "date_effet", name="uq_baux_identite"),
        # Filing refuses a term that is not a whole positive number of months, and computes
        # the end as effective date + term.
        CheckConstraint("duree_mois > 0", name="duree_mois"),
        CheckConstraint("date_fin > date_effet", name="date_fin"),
        CheckConstraint(CHECK_CONFIANCE, name="niveau_confiance"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    rapport_id: Mapped[int] = mapped_column(ForeignKey("rapports.id"), index=True)
    bailleur_id: Mapped[int] = mapped_column(ForeignKey("bailleurs.id"), index=True)
    type_diagnostic: Mapped[str] = mapped_column(ForeignKey("types_diagnostic.code"))
    # Normalised address + postal code + lot (normalisation.cle_identite_bien).
    cle_logement: Mapped[str] = mapped_column(String(400))
    adresse: Mapped[str] = mapped_column(String(300))
    code_postal: Mapped[str | None] = mapped_column(String(10))
    ville: Mapped[str | None] = mapped_column(String(120))
    type_logement: Mapped[str | None] = mapped_column(String(80))
    surface: Mapped[float | None] = mapped_column(Float)  # m²
    nb_pieces: Mapped[float | None] = mapped_column(Float)
    lot: Mapped[str | None] = mapped_column(String(40))
    date_signature: Mapped[date | None] = mapped_column(Date)
    date_effet: Mapped[date] = mapped_column(Date)
    duree_mois: Mapped[int] = mapped_column(Integer)
    date_fin: Mapped[date] = mapped_column(Date)
    loyer_hc: Mapped[float] = mapped_column(Float)  # €/month
    charges: Mapped[float | None] = mapped_column(Float)  # €/month
    modalite_charges: Mapped[str | None] = mapped_column(String(16))
    depot_garantie: Mapped[float | None] = mapped_column(Float)  # €
    indice_reference: Mapped[str | None] = mapped_column(String(120))
    synthese: Mapped[str | None] = mapped_column(Text)
    niveau_confiance: Mapped[float | None] = mapped_column(Float)
    extrait_justificatif: Mapped[str | None] = mapped_column(Text)
    maj_le: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)

    bailleur: Mapped[Bailleur] = relationship()
    locataires: Mapped[list[LocataireBail]] = relationship(
        back_populates="bail", cascade="all, delete-orphan", order_by="LocataireBail.position"
    )


class LocataireBail(Base):
    __tablename__ = "locataires_bail"
    # Tenants are numbered from 1 in the order of the document (versement).
    __table_args__ = (CheckConstraint("position >= 1", name="position"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    bail_id: Mapped[int] = mapped_column(ForeignKey("baux.id", ondelete="CASCADE"), index=True)
    position: Mapped[int] = mapped_column(Integer)
    nom: Mapped[str] = mapped_column(String(200))

    bail: Mapped[Bail] = relationship(back_populates="locataires")
