"""Données: ORM tables of the supplier invoices (docs/domaines.md §2.4, option B).

- ``fournisseurs``: the suppliers met in filed documents, one row per identifier;
- ``ref_fournisseurs``: the reference registry (CSV), checked by the quality engine;
- ``factures``: one row per filed invoice or credit note, identity key (supplier, number):
  re-filing the same document updates it, never duplicates it;
- ``lignes_facture``: the lines of a filed document.

Amounts are stored in euros (canonical unit), as printed: an AVOIR keeps its negative sign.
The migration ``0012_factures`` creates exactly these tables.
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


class Fournisseur(Base):
    __tablename__ = "fournisseurs"

    id: Mapped[int] = mapped_column(primary_key=True)
    # Normalised identifier (normalize_key): the identity of a supplier.
    cle_identite: Mapped[str] = mapped_column(String(80), unique=True)
    identifiant: Mapped[str] = mapped_column(String(80))
    raison_sociale: Mapped[str] = mapped_column(String(200))
    tva_intracom: Mapped[str | None] = mapped_column(String(40))
    adresse: Mapped[str | None] = mapped_column(String(300))
    code_postal: Mapped[str | None] = mapped_column(String(10))
    ville: Mapped[str | None] = mapped_column(String(120))


class RefFournisseur(ProvenanceReference, Base):
    """Reference registry of the suppliers (demo CSV ``fournisseurs.csv``)."""

    __tablename__ = "ref_fournisseurs"

    id: Mapped[int] = mapped_column(primary_key=True)
    identifiant: Mapped[str] = mapped_column(String(80), unique=True)
    raison_sociale: Mapped[str] = mapped_column(String(200))
    tva_intracom: Mapped[str | None] = mapped_column(String(40))
    adresse: Mapped[str | None] = mapped_column(String(300))
    code_postal: Mapped[str | None] = mapped_column(String(10))
    ville: Mapped[str | None] = mapped_column(String(120))


class Facture(Base):
    __tablename__ = "factures"
    __table_args__ = (
        # Identity key: one document number per supplier.
        UniqueConstraint("fournisseur_id", "numero", name="uq_factures_identite"),
        CheckConstraint(CHECK_CONFIANCE, name="niveau_confiance"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    rapport_id: Mapped[int] = mapped_column(ForeignKey("rapports.id"), index=True)
    fournisseur_id: Mapped[int] = mapped_column(ForeignKey("fournisseurs.id"), index=True)
    type_diagnostic: Mapped[str] = mapped_column(ForeignKey("types_diagnostic.code"))
    numero: Mapped[str] = mapped_column(String(80))
    date_facture: Mapped[date] = mapped_column(Date)
    date_echeance: Mapped[date | None] = mapped_column(Date)
    devise: Mapped[str | None] = mapped_column(String(8))
    facture_origine: Mapped[str | None] = mapped_column(String(80))
    client: Mapped[str | None] = mapped_column(String(200))
    client_adresse: Mapped[str | None] = mapped_column(String(300))
    total_ht: Mapped[float | None] = mapped_column(Float)
    total_tva: Mapped[float | None] = mapped_column(Float)
    total_ttc: Mapped[float | None] = mapped_column(Float)
    synthese: Mapped[str | None] = mapped_column(Text)
    niveau_confiance: Mapped[float | None] = mapped_column(Float)
    extrait_justificatif: Mapped[str | None] = mapped_column(Text)
    maj_le: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)

    fournisseur: Mapped[Fournisseur] = relationship()
    lignes: Mapped[list[LigneFacture]] = relationship(
        back_populates="facture", cascade="all, delete-orphan", order_by="LigneFacture.position"
    )


class LigneFacture(Base):
    __tablename__ = "lignes_facture"
    # Lines are numbered from 1 in the order of the document (versement).
    __table_args__ = (CheckConstraint("position >= 1", name="position"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    facture_id: Mapped[int] = mapped_column(
        ForeignKey("factures.id", ondelete="CASCADE"), index=True
    )
    position: Mapped[int] = mapped_column(Integer)
    code: Mapped[str | None] = mapped_column(String(16))
    designation: Mapped[str | None] = mapped_column(String(300))
    quantite: Mapped[float | None] = mapped_column(Float)
    prix_unitaire: Mapped[float | None] = mapped_column(Float)
    taux_tva: Mapped[float | None] = mapped_column(Float)
    montant_ht: Mapped[float | None] = mapped_column(Float)

    facture: Mapped[Facture] = relationship(back_populates="lignes")
