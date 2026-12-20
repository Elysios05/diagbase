"""Pipeline: writes one invoice or credit note into the invoice tables.

Identity keys: a supplier by its normalised identifier (``fournisseurs.cle_identite``), a
document by (supplier, number). Filing the same document again updates it (its lines are
rewritten), never duplicates it. A number already filed for the same supplier with **another**
total is refused (``VersementError``, the report goes to ERROR): the quality checks block it
first, and even a forced validation never overwrites an invoice.

Amounts are stored in euros, with their printed sign. Import rule (tests/chef/test_domaines.py):
only leaf modules here, never a service.
"""

from __future__ import annotations

from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from diagbase import models as m
from diagbase.domaines.factures.modeles import Facture, Fournisseur, LigneFacture
from diagbase.domaines.factures.schemas import ExtractionFactureBase
from diagbase.extraction.champs import Mesure
from diagbase.normalisation import normalize_key
from diagbase.pipeline.domaine import CommitSpec
from diagbase.unites import UnknownUnit, to_canonical

KIND = "montant"
TOLERANCE = 0.011


class VersementError(RuntimeError):
    pass


def _euros(mesure: Mesure | None) -> float | None:
    if mesure is None or mesure.valeur is None:
        return None
    try:
        return to_canonical(mesure.valeur, mesure.unite, KIND)[0]
    except UnknownUnit as exc:
        raise VersementError(str(exc)) from exc


def upsert_fournisseur(session: Session, ex: ExtractionFactureBase) -> Fournisseur:
    f = ex.fournisseur
    if not f.identifiant:
        raise VersementError("identifiant du fournisseur absent")
    cle = normalize_key(f.identifiant)
    row = session.scalar(select(Fournisseur).where(Fournisseur.cle_identite == cle))
    if row is None:
        row = Fournisseur(
            cle_identite=cle, identifiant=f.identifiant, raison_sociale=f.raison_sociale or ""
        )
        session.add(row)
    for attr in ("raison_sociale", "tva_intracom", "adresse", "code_postal", "ville"):
        value = getattr(f, attr)
        if value:
            setattr(row, attr, value)
    session.flush()
    return row


def commit_extraction(session: Session, rapport: m.Rapport, ex: ExtractionFactureBase) -> Facture:
    """Write ``ex`` into fournisseurs / factures / lignes_facture. The caller commits."""
    if not ex.numero:
        raise VersementError("numéro de facture absent")
    if ex.date_facture is None:
        raise VersementError("date de facture absente")
    fournisseur = upsert_fournisseur(session, ex)
    ttc = _euros(ex.total_ttc)
    row = session.scalar(
        select(Facture).where(Facture.fournisseur_id == fournisseur.id, Facture.numero == ex.numero)
    )
    if row is not None and not (
        ttc is not None and row.total_ttc is not None and abs(ttc - row.total_ttc) <= TOLERANCE
    ):
        raise VersementError(
            f"n° {ex.numero} déjà versé pour ce fournisseur avec un autre montant : refusé"
        )
    if row is None:
        row = Facture(fournisseur_id=fournisseur.id, numero=ex.numero)
        session.add(row)
    row.rapport_id = rapport.id
    row.type_diagnostic = str(ex.type_diagnostic)  # type: ignore[attr-defined]
    row.date_facture = ex.date_facture
    row.date_echeance = ex.date_echeance
    row.devise = ex.devise
    row.facture_origine = ex.facture_origine
    row.client = ex.client.raison_sociale
    row.client_adresse = ex.client.adresse
    row.total_ht = _euros(ex.total_ht)
    row.total_tva = _euros(ex.total_tva)
    row.total_ttc = ttc
    row.synthese = ex.synthese
    row.niveau_confiance = ex.niveau_confiance
    row.extrait_justificatif = ex.extrait_justificatif
    row.lignes = [
        LigneFacture(
            position=i,
            code=ln.code,
            designation=ln.designation,
            quantite=ln.quantite,
            prix_unitaire=_euros(ln.prix_unitaire),
            taux_tva=ln.taux_tva,
            montant_ht=_euros(ln.montant_ht),
        )
        for i, ln in enumerate(ex.lignes, start=1)
    ]
    session.flush()
    return row


def commit(session: Session, rapport: m.Rapport, ex: BaseModel) -> str:
    """``CommitSpec.commit``: file ``ex`` and return the journal line."""
    if not isinstance(ex, ExtractionFactureBase):
        raise TypeError(f"extraction étrangère au domaine factures : {type(ex).__name__}")
    row = commit_extraction(session, rapport, ex)
    nature = "avoir" if row.type_diagnostic == "AVOIR" else "facture"
    return f"{nature} n° {row.id} versée ({row.numero})"


COMMIT = CommitSpec(commit=commit)
