"""Interface: home page indicator of the vehicle tests, their written results."""

from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from diagbase.domaines.controle_technique.modeles import ControleTechnique
from diagbase.domaines.controle_technique.types import TYPES_DOCUMENT
from diagbase.tableau_domaine import Indicateur, Ligne, TableauSpec

RESULTATS: dict[str, str] = {
    "FAVORABLE": "Favorable",
    "DEFAVORABLE_MAJEURE": "Défavorable (majeure)",
    "DEFAVORABLE_CRITIQUE": "Défavorable (critique)",
}


def resultats(session: Session) -> Indicateur:
    """Filed tests and re-tests by result; a missing result is never counted as favourable."""
    par_resultat = {
        resultat: nombre
        for resultat, nombre in session.execute(
            select(ControleTechnique.resultat, func.count()).group_by(ControleTechnique.resultat)
        ).all()
    }
    lignes = tuple(
        Ligne(
            code=code,
            libelle=libelle,
            valeur=par_resultat.get(code, 0),
            nombre=par_resultat.get(code, 0),
        )
        for code, libelle in RESULTATS.items()
    )
    total = sum(par_resultat.values())
    return Indicateur(
        titre="Résultats des contrôles",
        unite="documents",
        document="contrôle versé",
        documents="contrôles versés",
        nb_documents=total,
        sans_valeur=total - sum(ligne.nombre for ligne in lignes),
        lignes=lignes,
    )


TABLEAU = TableauSpec(types=tuple(t.code for t in TYPES_DOCUMENT), indicateur=resultats)
