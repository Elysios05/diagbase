"""Interface: home page indicator of the leases, the average rent without charges."""

from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from diagbase.domaines.baux.modeles import Bail
from diagbase.domaines.baux.types import TYPES_DOCUMENT
from diagbase.tableau_domaine import Indicateur, Ligne, TableauSpec


def loyers_moyens(session: Session) -> Indicateur:
    """Average monthly rent, overall and by type of lease (``AVG`` skips the empty rents)."""
    nb, nb_loyers, moyenne = session.execute(
        select(func.count(), func.count(Bail.loyer_hc), func.avg(Bail.loyer_hc)).select_from(Bail)
    ).one()
    par_type = {
        code: (loyer, n)
        for code, loyer, n in session.execute(
            select(
                Bail.type_diagnostic, func.avg(Bail.loyer_hc), func.count(Bail.loyer_hc)
            ).group_by(Bail.type_diagnostic)
        ).all()
    }
    lignes = []
    for t in TYPES_DOCUMENT:
        loyer, n = par_type.get(t.code, (None, 0))
        lignes.append(
            Ligne(
                code=t.code,
                libelle=t.libelle_court,
                valeur=None if loyer is None else round(loyer, 2),
                nombre=n,
            )
        )
    return Indicateur(
        titre="Loyer moyen",
        unite="€/mois",
        document="bail versé",
        documents="baux versés",
        nb_documents=nb,
        sans_valeur=nb - nb_loyers,
        lignes=tuple(lignes),
        chiffre=None if moyenne is None else round(moyenne, 2),
        chiffre_libelle="par mois, hors charges",
    )


TABLEAU = TableauSpec(types=tuple(t.code for t in TYPES_DOCUMENT), indicateur=loyers_moyens)
