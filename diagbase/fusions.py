"""History and undo of entity merges (properties or diagnosticians).

A merge moves diagnostics from a *source* entity to a *cible* (target) entity, may delete
duplicate diagnostics, fills empty fields of the target and deletes the source. To undo it
exactly, we keep a copy of every affected row before and right after the merge:

- the two entity rows (``biens`` or ``diagnostiqueurs``) ;
- the diagnostics attached to either entity ;
- the control points and measures of those diagnostics.

Usage by the code that performs the merge::

    avant = capturer_etat(session, "bien", source_id, cible_id)
    ops.merge_biens(session, source_id, cible_id, acteur)
    enregistrer_fusion(session, "bien", source_id, cible_id, avant, acteur)

and to undo it::

    annuler_fusion(session, fusion_id, acteur)

Undo is refused (:class:`FusionNonAnnulable`) when the affected rows changed since the merge
(a later merge, a new diagnostic on the target, a correction…): restoring the old rows would
silently lose that later work. The caller commits or rolls back the session.
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Any, Literal

from sqlalchemy import Date, DateTime, Table, delete, insert, select, update
from sqlalchemy.orm import Session

from diagbase import historique
from diagbase import models as m
from diagbase.db import Base

Entite = Literal["bien", "diagnostiqueur"]

# Table of each entity and the column of ``diagnostics`` that points to it.
_ENTITE_TABLE: dict[str, str] = {"bien": "biens", "diagnostiqueur": "diagnostiqueurs"}
_ENTITE_FK: dict[str, str] = {"bien": "bien_id", "diagnostiqueur": "diagnostiqueur_id"}
# Children of a diagnostic, all linked by ``diagnostic_id``.
_ENFANTS = ("points_controle", "mesures")

Etat = dict[str, list[dict[str, Any]]]


class FusionNonAnnulable(ValueError):
    """The merge cannot be undone (unknown, already undone, or data changed since)."""


def _table(name: str) -> Table:
    return Base.metadata.tables[name]


def _to_json(value: Any) -> Any:
    """Dates are stored as ISO text in the JSON snapshot; other values are JSON as is."""
    if isinstance(value, date):  # also covers datetime
        return value.isoformat()
    return value


def _from_json(table: Table, row: dict[str, Any]) -> dict[str, Any]:
    """Inverse of :func:`_to_json`, using the column types of ``table``."""
    out: dict[str, Any] = {}
    for key, value in row.items():
        column_type = table.c[key].type
        if value is not None and isinstance(column_type, DateTime):
            value = datetime.fromisoformat(value)
        elif value is not None and isinstance(column_type, Date):
            value = date.fromisoformat(value)
        out[key] = value
    return out


def _rows(session: Session, table: Table, column: str, ids: list[int]) -> list[dict[str, Any]]:
    """Rows of ``table`` whose ``column`` is in ``ids``, as JSON-ready dicts sorted by id."""
    if not ids:
        return []
    stmt = select(table).where(table.c[column].in_(ids)).order_by(table.c.id)
    return [
        {key: _to_json(value) for key, value in row.items()}
        for row in session.execute(stmt).mappings()
    ]


def capturer_etat(session: Session, entite: Entite, source_id: int, cible_id: int) -> Etat:
    """Copy of every row a merge of ``source_id`` into ``cible_id`` can change."""
    if entite not in _ENTITE_TABLE:
        raise ValueError(f"entité inconnue : {entite}")
    session.flush()  # make pending ORM changes visible to the SELECTs below
    ids = [source_id, cible_id]
    table_entite = _ENTITE_TABLE[entite]
    etat: Etat = {
        table_entite: _rows(session, _table(table_entite), "id", ids),
        "diagnostics": _rows(session, _table("diagnostics"), _ENTITE_FK[entite], ids),
    }
    diagnostic_ids = [row["id"] for row in etat["diagnostics"]]
    for enfant in _ENFANTS:
        etat[enfant] = _rows(session, _table(enfant), "diagnostic_id", diagnostic_ids)
    return etat


def enregistrer_fusion(
    session: Session,
    entite: Entite,
    source_id: int,
    cible_id: int,
    avant: Etat,
    acteur: str,
) -> m.Fusion:
    """Store the history of a merge that just happened (``avant`` from :func:`capturer_etat`)."""
    fusion = m.Fusion(
        entite=entite,
        source_id=source_id,
        cible_id=cible_id,
        acteur=acteur,
        avant=avant,
        apres=capturer_etat(session, entite, source_id, cible_id),
    )
    session.add(fusion)
    session.flush()
    _noter_valeurs(
        session,
        entite,
        avant,
        fusion.apres,
        acteur,
        f"fusion n° {fusion.id} : {entite} n° {source_id} fusionné dans n° {cible_id}",
    )
    return fusion


def lister_fusions(session: Session, limite: int = 100) -> list[m.Fusion]:
    """Most recent merges first (undone ones included, see ``annulee_le``)."""
    stmt = select(m.Fusion).order_by(m.Fusion.id.desc()).limit(limite)
    return list(session.scalars(stmt))


def annuler_fusion(session: Session, fusion_id: int, acteur: str) -> m.Fusion:
    """Put every row touched by the merge back exactly as it was before it.

    Raises :class:`FusionNonAnnulable` if the merge is unknown, already undone, or if the
    affected rows changed since the merge. Logs the undo in ``journal``.
    """
    fusion = session.get(m.Fusion, fusion_id)
    if fusion is None:
        raise FusionNonAnnulable(f"fusion n° {fusion_id} introuvable")
    if fusion.annulee_le is not None:
        raise FusionNonAnnulable(f"fusion n° {fusion_id} déjà annulée")
    suivantes = _fusions_suivantes(session, fusion)
    if suivantes:
        numeros = ", ".join(f"n° {i}" for i in suivantes)
        raise FusionNonAnnulable(f"annule d'abord la ou les fusions suivantes : {numeros}")
    entite: Entite = "bien" if fusion.entite == "bien" else "diagnostiqueur"
    actuel = capturer_etat(session, entite, fusion.source_id, fusion.cible_id)
    if actuel != fusion.apres:
        raise FusionNonAnnulable("les données ont été modifiées depuis la fusion")

    table_entite = _ENTITE_TABLE[entite]
    # 1. Delete the rows that did not exist before: children first, for the foreign keys.
    for name in (*_ENFANTS, "diagnostics", table_entite):
        _supprimer_nouvelles(session, _table(name), fusion.avant[name], actuel[name])
    # 2. Restore the rows: parents first. Updates before inserts, so that a diagnostic moved
    #    back to the source frees its identity key on the target before a deleted duplicate
    #    is re-inserted there.
    for name in (table_entite, "diagnostics", *_ENFANTS):
        _restaurer(session, _table(name), fusion.avant[name], actuel[name])

    _noter_valeurs(
        session,
        entite,
        actuel,
        fusion.avant,
        acteur,
        f"annulation de la fusion n° {fusion.id}",
    )
    fusion.annulee_le = m.utcnow()
    fusion.annulee_par = acteur
    session.add(
        m.Journal(
            rapport_id=None,
            evenement="annulation_fusion",
            acteur=acteur,
            detail=(
                f"fusion n° {fusion.id} annulée : {fusion.entite} n° {fusion.source_id} "
                f"séparé de n° {fusion.cible_id}"
            ),
        )
    )
    session.flush()
    # The ORM objects loaded before still hold the merged values: reload them on next access.
    session.expire_all()
    return fusion


# Columns of an entity that are not values read in a report (technical keys).
_COLONNES_TECHNIQUES = {"id", "adresse_normalisee", "cle_identite"}


def _noter_valeurs(
    session: Session, entite: Entite, depart: Etat, arrivee: Etat, acteur: str, motif: str
) -> None:
    """Value history (issue #131): a report whose diagnostic now points to an entity with
    other values (another property or diagnostician, or a completed field) sees those values
    change. One row per report and field, path ``<entite>.<colonne>`` (e.g. ``bien.lot``).
    Diagnostics that exist on one side only (a duplicate removed or restored) are skipped."""
    table_entite, fk = _ENTITE_TABLE[entite], _ENTITE_FK[entite]
    entites_depart = {row["id"]: row for row in depart[table_entite]}
    entites_arrivee = {row["id"]: row for row in arrivee[table_entite]}
    diagnostics_depart = {row["id"]: row for row in depart["diagnostics"]}
    for diag in arrivee["diagnostics"]:
        if diag["id"] not in diagnostics_depart:
            continue
        ancienne = entites_depart.get(diagnostics_depart[diag["id"]][fk], {})
        nouvelle = entites_arrivee.get(diag[fk], {})
        for colonne in sorted((ancienne.keys() | nouvelle.keys()) - _COLONNES_TECHNIQUES):
            historique.noter_changement(
                session,
                diag["rapport_id"],
                f"{entite}.{colonne}",
                ancienne.get(colonne),
                nouvelle.get(colonne),
                source=m.SourceChangement.FUSION,
                utilisateur=acteur,
                motif=motif,
            )


def _fusions_suivantes(session: Session, fusion: m.Fusion) -> list[int]:
    """Later merges, not undone, that touch the same entities: they must be undone first.

    Checked even when the rows look unchanged: undoing out of order would leave the later
    merge impossible to undo.
    """
    ids = (fusion.source_id, fusion.cible_id)
    stmt = (
        select(m.Fusion.id)
        .where(
            m.Fusion.entite == fusion.entite,
            m.Fusion.id > fusion.id,
            m.Fusion.annulee_le.is_(None),
            m.Fusion.source_id.in_(ids) | m.Fusion.cible_id.in_(ids),
        )
        .order_by(m.Fusion.id.desc())
    )
    return list(session.scalars(stmt))


def _supprimer_nouvelles(
    session: Session, table: Table, avant: list[dict[str, Any]], actuel: list[dict[str, Any]]
) -> None:
    ids_avant = {row["id"] for row in avant}
    nouvelles = [row["id"] for row in actuel if row["id"] not in ids_avant]
    if nouvelles:
        session.execute(delete(table).where(table.c.id.in_(nouvelles)))


def _restaurer(
    session: Session, table: Table, avant: list[dict[str, Any]], actuel: list[dict[str, Any]]
) -> None:
    actuels = {row["id"]: row for row in actuel}
    # Every column is written explicitly, so ``onupdate`` defaults (``maj_le``) do not fire.
    for row in avant:
        if row["id"] in actuels and actuels[row["id"]] != row:
            values = _from_json(table, row)
            session.execute(update(table).where(table.c.id == row["id"]).values(values))
    for row in avant:
        if row["id"] not in actuels:
            session.execute(insert(table).values(_from_json(table, row)))
