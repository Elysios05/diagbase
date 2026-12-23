"""Interface: home page indicator of real estate, the energy classes of the filed DPE."""

from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from diagbase.models import Diagnostic
from diagbase.tableau_domaine import Indicateur, Ligne, TableauSpec

DPE = "DPE"
CLASSES = ("A", "B", "C", "D", "E", "F", "G")


def classes_energie(session: Session) -> Indicateur:
    """Current DPE by energy class (one replaced by a newer filing is not counted)."""
    par_classe = {
        classe: nombre
        for classe, nombre in session.execute(
            select(Diagnostic.classe, func.count())
            .where(Diagnostic.type_diagnostic == DPE, Diagnostic.statut == "actif")
            .group_by(Diagnostic.classe)
        ).all()
    }
    lignes = tuple(
        Ligne(
            code=c, libelle=f"Classe {c}", valeur=par_classe.get(c, 0), nombre=par_classe.get(c, 0)
        )
        for c in CLASSES
    )
    total = sum(par_classe.values())
    return Indicateur(
        titre="Classes énergie des DPE",
        unite="documents",
        document="DPE versé",
        documents="DPE versés",
        nb_documents=total,
        sans_valeur=total - sum(ligne.nombre for ligne in lignes),
        lignes=lignes,
    )


TABLEAU = TableauSpec(types=(DPE,), indicateur=classes_energie)
