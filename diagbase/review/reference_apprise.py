"""Reference learnt in review (issue #219).

When a reviewer validates a report, the entities of its domain that the registry does not know
yet (diagnostician, property, supplier, test centre, landlord) enter the registry, with their
provenance: « apprise par la revue », date, reviewer, report. The following documents are
compared with them.

Prudent rules (docs/domaines.md §5, #219):

- nothing is learnt into an **official** registry (one with rows loaded from its CSV file): an
  entity absent from the official registry stays suspicious, a reviewer cannot whitewash it;
- nothing is learnt from a **forced** validation, nor from a report that would not be valid
  after the reviewer's decisions (blocking error or score under the threshold): a document
  with other errors teaches nothing;
- a learnt row never overwrites a row (loaded or learnt): only absent entities are added;
- the administrator may list, correct or remove the learnt rows (never the loaded ones: they
  come from the CSV file) and export a registry in the format of its CSV file.
"""

from __future__ import annotations

import csv
import io
from dataclasses import dataclass
from typing import Any

from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from diagbase import models as m
from diagbase.domaines import DOMAINES, domain_of_type
from diagbase.pipeline.states import journal
from diagbase.quality.aliases import AliasIndex
from diagbase.quality.domaine import OFFICIEL, RegistreSpec, etat_registre

EVENEMENT = "reference"


class ReferenceApprise(ValueError):
    """A refused request on a learnt registry; the message is in French for the screen."""


class EntreeIntrouvable(ReferenceApprise):
    pass


@dataclass(frozen=True)
class Registre:
    domaine: str
    spec: RegistreSpec


def registres(domaine: str | None = None) -> list[Registre]:
    """Every learnable registry, in the order of the domain registry (``None``: all)."""
    return [
        Registre(code, spec)
        for code, d in DOMAINES.items()
        if domaine is None or code == domaine
        for spec in d.quality.registres
    ]


def registre(code: str) -> Registre:
    found = next((r for r in registres() if r.spec.code == code), None)
    if found is None:
        raise EntreeIntrouvable(f"registre « {code} » inconnu")
    return found


def _resume(spec: RegistreSpec, valeurs: dict[str, Any]) -> str:
    return f"{spec.libelle} « {valeurs.get(spec.cle)} »"


# --- Learning ------------------------------------------------------------------------------


def apprendre(session: Session, rapport: m.Rapport, ex: BaseModel, user: str) -> list[str]:
    """Add the unknown entities of ``ex`` (validated by ``user``) to the learnt registries of
    its domain. The caller has checked that the report is valid after the decisions and that
    the validation is not forced. Returns one French line per entry learnt (journaled too)."""
    type_code = rapport.type_detecte or (rapport.json_extrait or {}).get("type_diagnostic")
    try:
        domain = domain_of_type(str(type_code))
    except KeyError:
        return []
    aliases = AliasIndex(session)
    appris: list[str] = []
    for spec in domain.quality.registres:
        if etat_registre(session, spec.table) == OFFICIEL:
            continue
        valeurs = spec.a_apprendre(session, ex, aliases)
        if valeurs is None:
            continue
        if spec.prefixe and not valeurs.get(spec.cle):
            valeurs[spec.cle] = f"{spec.prefixe}{rapport.id}"
        cle = getattr(spec.table, spec.cle)
        if session.scalar(select(spec.table.id).where(cle == valeurs[spec.cle])) is not None:
            continue  # same key spelt the same: never overwritten
        session.add(
            spec.table(
                **valeurs,
                provenance=m.PROVENANCE_APPRISE,
                appris_le=m.utcnow(),
                appris_par=user,
                appris_rapport_id=rapport.id,
            )
        )
        session.flush()
        ligne = f"{_resume(spec, valeurs)} ajouté à la référence (appris par la revue)"
        journal(session, rapport.id, EVENEMENT, user, ligne)
        appris.append(ligne)
    return appris


# --- Administration ------------------------------------------------------------------------


def entree(spec: RegistreSpec, row: Any) -> dict[str, Any]:
    """One row of a registry for the admin screen, values in the CSV format."""
    return {
        "id": row.id,
        "valeurs": spec.vers_csv(row),
        "provenance": row.provenance,
        "appris_le": row.appris_le.isoformat(timespec="seconds") if row.appris_le else None,
        "appris_par": row.appris_par,
        "appris_rapport_id": row.appris_rapport_id,
    }


def lister(session: Session, domaine: str | None = None) -> list[dict[str, Any]]:
    """Every registry with its counts and its learnt rows (the loaded rows are only counted:
    they are read in the CSV file)."""
    out = []
    for r in registres(domaine):
        spec = r.spec
        rows = session.scalars(select(spec.table).order_by(spec.table.id)).all()
        apprises = [row for row in rows if row.provenance == m.PROVENANCE_APPRISE]
        out.append(
            {
                "domaine": r.domaine,
                "code": spec.code,
                "titre": spec.titre,
                "fichier": spec.fichier,
                "colonnes": list(spec.colonnes),
                "cle": spec.cle,  # the CSV column of the key has the ORM column's name
                "etat": etat_registre(session, spec.table),
                "nb_chargees": len(rows) - len(apprises),
                "nb_apprises": len(apprises),
                "apprises": [entree(spec, row) for row in apprises],
            }
        )
    return out


def _origine(row: Any) -> str:
    return f" (appris du rapport n° {row.appris_rapport_id})" if row.appris_rapport_id else ""


def _learnt_row(session: Session, spec: RegistreSpec, entree_id: int) -> Any:
    row = session.get(spec.table, entree_id)
    if row is None:
        raise EntreeIntrouvable(f"entrée n° {entree_id} introuvable dans « {spec.titre} »")
    if row.provenance != m.PROVENANCE_APPRISE:
        raise ReferenceApprise(
            "cette entrée vient du fichier de référence : corrigez le fichier CSV puis "
            "rechargez la référence"
        )
    return row


def corriger(
    session: Session, code: str, entree_id: int, valeurs: dict[str, str | None], user: str
) -> dict[str, Any]:
    """Correct a learnt row; ``valeurs`` are in the CSV format (missing columns unchanged).
    The key may change, but never onto the key of another row."""
    spec = registre(code).spec
    row = _learnt_row(session, spec, entree_id)
    inconnues = set(valeurs) - set(spec.colonnes)
    if inconnues:
        raise ReferenceApprise(f"colonne(s) inconnue(s) : {', '.join(sorted(inconnues))}")
    fusion: dict[str, str | None] = {**spec.vers_csv(row), **valeurs}
    nouvelles = spec.depuis_csv(fusion)  # ValueError with a French message
    cle = getattr(spec.table, spec.cle)
    autre = session.scalar(
        select(spec.table.id).where(cle == nouvelles[spec.cle], spec.table.id != row.id)
    )
    if autre is not None:
        raise ReferenceApprise(f"une autre entrée a déjà la clé « {nouvelles[spec.cle]} »")
    avant = spec.vers_csv(row)
    for col, value in nouvelles.items():
        setattr(row, col, value)
    session.flush()
    apres = spec.vers_csv(row)
    changes = [
        f"{c} : « {avant[c]} » → « {apres[c]} »" for c in spec.colonnes if avant[c] != apres[c]
    ]
    # Not attached to the report (it may be archived): the detail names it.
    journal(
        session,
        None,
        EVENEMENT,
        user,
        f"{_resume(spec, nouvelles)}{_origine(row)} corrigé "
        f"({'; '.join(changes) or 'aucun changement'})",
    )
    return entree(spec, row)


def retirer(session: Session, code: str, entree_id: int, user: str) -> None:
    """Remove a learnt row: the following documents are no longer compared with it."""
    spec = registre(code).spec
    row = _learnt_row(session, spec, entree_id)
    resume = f"{_resume(spec, spec.vers_csv(row))}{_origine(row)}"
    session.delete(row)
    session.flush()
    journal(session, None, EVENEMENT, user, f"{resume} retiré de la référence apprise")


def exporter_csv(session: Session, code: str, apprises_seulement: bool = False) -> str:
    """The registry in the format of its CSV file (same columns, same order): loading the file
    makes every row a loaded one. ``apprises_seulement``: the learnt rows only."""
    spec = registre(code).spec
    query = select(spec.table).order_by(spec.table.id)
    if apprises_seulement:
        query = query.where(spec.table.provenance == m.PROVENANCE_APPRISE)
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=list(spec.colonnes), lineterminator="\n")
    writer.writeheader()
    for row in session.scalars(query):
        writer.writerow(spec.vers_csv(row))
    return buffer.getvalue()
