"""History of the extracted values of a report (issue #131).

Every piece of code that changes an extracted value (review decision, alias, merge,
re-extraction, administrative action) calls :func:`noter_changement` — or
:func:`noter_differences` to compare two whole extractions — in the same transaction as the
change. Rows are only ever added (``models.HistoriqueValeur`` refuses updates and deletes).

A field is named by its path, the same as the keys of ``Rapport.positions``: ``bien.adresse``,
``resultat.points_controle[2].resultat``. The caller commits.
"""

from __future__ import annotations

from typing import Any, Literal

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from diagbase import models as m
from diagbase.models import SourceChangement


def utilisateur_id(session: Session, login: str | None) -> int | None:
    """Id of the account ``login``; None for an automatic change or an unknown login."""
    if not login:
        return None
    with session.no_autoflush:
        return session.scalar(select(m.Utilisateur.id).where(m.Utilisateur.login == login))


def _ajouter(
    session: Session,
    rapport_id: int,
    champ: str,
    ancienne: Any,
    nouvelle: Any,
    source: SourceChangement,
    id_utilisateur: int | None,
    motif: str | None,
) -> m.HistoriqueValeur | None:
    if ancienne == nouvelle:
        return None
    ligne = m.HistoriqueValeur(
        rapport_id=rapport_id,
        champ=champ,
        ancienne_valeur=ancienne,
        nouvelle_valeur=nouvelle,
        source=source.value,
        utilisateur_id=id_utilisateur,
        motif=motif,
    )
    session.add(ligne)
    return ligne


def noter_changement(
    session: Session,
    rapport_id: int,
    champ: str,
    ancienne: Any,
    nouvelle: Any,
    *,
    source: SourceChangement,
    utilisateur: str | None,
    motif: str | None = None,
) -> m.HistoriqueValeur | None:
    """Record that ``champ`` of report ``rapport_id`` went from ``ancienne`` to ``nouvelle``.

    Values must be JSON (what ``json_extrait`` holds). ``utilisateur`` is the login of the
    person who made the change, None for an automatic one. Nothing is recorded (and None is
    returned) when the value did not change.
    """
    if ancienne == nouvelle:
        return None
    return _ajouter(
        session,
        rapport_id,
        champ,
        ancienne,
        nouvelle,
        source,
        utilisateur_id(session, utilisateur),
        motif,
    )


def chemins(valeur: Any, prefixe: str = "") -> dict[str, Any]:
    """Every non-empty leaf value of a JSON document, keyed by its path.

    ``{"bien": {"adresse": "x"}, "resultat": {"points_controle": [{"code": "E01"}]}}`` gives
    ``{"bien.adresse": "x", "resultat.points_controle[0].code": "E01"}``. ``None`` leaves and
    empty containers are left out: they hold no value.
    """
    out: dict[str, Any] = {}
    if isinstance(valeur, dict):
        for cle, sous in valeur.items():
            out.update(chemins(sous, f"{prefixe}.{cle}" if prefixe else str(cle)))
    elif isinstance(valeur, list):
        for i, sous in enumerate(valeur):
            out.update(chemins(sous, f"{prefixe}[{i}]"))
    elif valeur is not None:
        out[prefixe] = valeur
    return out


def noter_differences(
    session: Session,
    rapport_id: int,
    avant: dict[str, Any] | None,
    apres: dict[str, Any] | None,
    *,
    source: SourceChangement,
    utilisateur: str | None,
    motif: str | None = None,
) -> int:
    """Record one row per field that differs between two extractions; returns the count.

    ``apres=None`` records the erasure of every value (e.g. before a re-extraction).
    """
    valeurs_avant, valeurs_apres = chemins(avant), chemins(apres)
    id_utilisateur = utilisateur_id(session, utilisateur)
    n = 0
    for champ in sorted(valeurs_avant.keys() | valeurs_apres.keys()):
        ligne = _ajouter(
            session,
            rapport_id,
            champ,
            valeurs_avant.get(champ),
            valeurs_apres.get(champ),
            source,
            id_utilisateur,
            motif,
        )
        n += ligne is not None
    return n


def noter_changement_entite(
    session: Session,
    entite: Literal["bien", "diagnostiqueur"],
    entite_id: int,
    colonne: str,
    ancienne: Any,
    nouvelle: Any,
    *,
    source: SourceChangement,
    utilisateur: str | None,
    motif: str | None = None,
) -> int:
    """Record a change made on a property or diagnostician row (e.g. a standardisation) for
    every report whose diagnostic points to it; path ``<entite>.<colonne>``. Returns the count.
    """
    if ancienne == nouvelle:
        return 0
    fk = m.Diagnostic.bien_id if entite == "bien" else m.Diagnostic.diagnostiqueur_id
    with session.no_autoflush:
        rapport_ids = session.scalars(
            select(m.Diagnostic.rapport_id).where(fk == entite_id).distinct()
        ).all()
    id_utilisateur = utilisateur_id(session, utilisateur)
    for rapport_id in sorted(rapport_ids):
        _ajouter(
            session,
            rapport_id,
            f"{entite}.{colonne}",
            ancienne,
            nouvelle,
            source,
            id_utilisateur,
            motif,
        )
    return len(rapport_ids)


def lister_historique(session: Session, rapport_id: int) -> list[m.HistoriqueValeur]:
    """Changes of one report, oldest first."""
    stmt = (
        select(m.HistoriqueValeur)
        .where(m.HistoriqueValeur.rapport_id == rapport_id)
        .order_by(m.HistoriqueValeur.id)
        # The account of each row in one extra query, not one per row.
        .options(selectinload(m.HistoriqueValeur.utilisateur))
    )
    return list(session.scalars(stmt))
