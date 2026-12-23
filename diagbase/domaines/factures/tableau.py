"""Interface: home page of the invoices, amounts by supplier and preview of a document."""

from __future__ import annotations

from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from diagbase.domaines.factures.modeles import Facture, Fournisseur
from diagbase.domaines.factures.types import TYPES_DOCUMENT
from diagbase.tableau_domaine import Apercu, Indicateur, Ligne, TableauSpec
from diagbase.unites import UnknownUnit, to_canonical

NB_FOURNISSEURS = 5


def montants_par_fournisseur(session: Session) -> Indicateur:
    """Total TTC by supplier, biggest first. A credit note has a negative total: it is deducted.

    ``COUNT(total_ttc)`` and ``SUM`` skip the empty amounts: they never count as zero."""
    nb, nb_montants, total = session.execute(
        select(
            func.count(), func.count(Facture.total_ttc), func.sum(Facture.total_ttc)
        ).select_from(Facture)
    ).one()
    somme = func.sum(Facture.total_ttc)
    par_fournisseur = session.execute(
        select(
            Fournisseur.id,
            Fournisseur.raison_sociale,
            Fournisseur.identifiant,
            somme,
            func.count(Facture.total_ttc),
        )
        .join(Facture, Facture.fournisseur_id == Fournisseur.id)
        .where(Facture.total_ttc.is_not(None))
        .group_by(Fournisseur.id, Fournisseur.raison_sociale, Fournisseur.identifiant)
        .order_by(somme.desc(), Fournisseur.id)
    ).all()
    return Indicateur(
        titre="Montants par fournisseur",
        unite="€",
        document="document versé",
        documents="documents versés",
        nb_documents=nb,
        sans_valeur=nb - nb_montants,
        lignes=tuple(
            Ligne(code=str(id_), libelle=nom or identifiant, valeur=round(montant, 2), nombre=n)
            for id_, nom, identifiant, montant, n in par_fournisseur[:NB_FOURNISSEURS]
            if montant is not None
        ),
        lignes_masquees=max(0, len(par_fournisseur) - NB_FOURNISSEURS),
        chiffre=None if total is None else round(total, 2),
        chiffre_libelle="total TTC, avoirs déduits",
    )


def apercu(extrait: dict[str, Any]) -> Apercu:
    """Supplier and total TTC as read in the document. An amount whose unit is absent or
    unknown is not shown: it could be wrong by a factor of a thousand."""
    fournisseur = extrait.get("fournisseur")
    tiers = fournisseur.get("raison_sociale") if isinstance(fournisseur, dict) else None
    total = extrait.get("total_ttc")
    montant = None
    if isinstance(total, dict) and isinstance(total.get("valeur"), int | float):
        try:
            montant = to_canonical(total["valeur"], total.get("unite"), "montant")[0]
        except UnknownUnit:
            montant = None
    return Apercu(tiers=tiers if isinstance(tiers, str) and tiers else None, montant=montant)


TABLEAU = TableauSpec(
    types=tuple(t.code for t in TYPES_DOCUMENT),
    indicateur=montants_par_fournisseur,
    apercu=apercu,
)
