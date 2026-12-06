"""Duplicate diagnosticians: detection, preview and recorded merge (issue #77).

Two diagnosticians are a *probable duplicate* when their normalised company name AND their
certifying body are the same (``cle_doublon``). The certification number is not compared: a
duplicate usually comes from a report where it was read differently.

A merge is never automatic. The screens must first show :func:`apercu_fusion`, then call
:func:`fusionner_diagnostiqueurs` with ``confirme=True`` once an administrator has agreed.
The merge is recorded in ``fusions`` (entity ``"diagnostiqueur"``) and can be undone with
:func:`diagbase.fusions.annuler_fusion`, exactly like a property merge.

Calling order, in the caller's transaction (the caller commits)::

    groupes = detecter_doublons(session)                       # 1. list the groups
    apercu = apercu_fusion(session, source_id, cible_id)       # 2. show what would happen
    res = fusionner_diagnostiqueurs(session, source_id, cible_id, "admin", confirme=True)
    # res["fusion_id"] identifies the history entry
"""

from __future__ import annotations

from dataclasses import dataclass, field

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from diagbase import fusions
from diagbase import models as m
from diagbase.normalisation import normalize_key
from diagbase.pipeline.states import journal

# Fields of the target that are filled from the source when empty.
CHAMPS_COMPLETES = ("organisme_certificateur", "nom_operateur")


class FusionNonConfirmee(ValueError):
    """The merge was requested without the administrator's confirmation."""


@dataclass
class MembreDoublon:
    id: int
    raison_sociale: str
    numero_certification: str
    organisme_certificateur: str | None
    nb_diagnostics: int


@dataclass
class GroupeDoublons:
    """Diagnosticians that look like the same one. ``cible_suggeree_id`` = the one with the most
    diagnostics (lowest id on a tie): a suggestion, the administrator decides."""

    cle: str
    membres: list[MembreDoublon]
    cible_suggeree_id: int


@dataclass
class ApercuFusion:
    source: MembreDoublon
    cible: MembreDoublon
    doublon_probable: bool
    diagnostics_deplaces: int  # moved to the target as they are
    diagnostics_fusionnes: (
        int  # same (property, type, visit date) on both: the oldest report is dropped
    )
    champs_completes: list[str] = field(default_factory=list)  # empty fields of the target filled
    avertissements: list[str] = field(default_factory=list)


def cle_doublon(raison_sociale: str | None, organisme: str | None) -> str | None:
    """Matching key (no case, accents or punctuation). ``None`` when a part is missing: we
    cannot say that two unknowns are the same."""
    nom, org = normalize_key(raison_sociale), normalize_key(organisme)
    if not nom or not org:
        return None
    return f"{nom}|{org}"


def _compter_diagnostics(session: Session) -> dict[int, int]:
    stmt = select(m.Diagnostic.diagnostiqueur_id, func.count()).group_by(
        m.Diagnostic.diagnostiqueur_id
    )
    return {dq_id: n for dq_id, n in session.execute(stmt)}


def _membre(d: m.Diagnostiqueur, nb: int) -> MembreDoublon:
    return MembreDoublon(
        id=d.id,
        raison_sociale=d.raison_sociale,
        numero_certification=d.numero_certification,
        organisme_certificateur=d.organisme_certificateur,
        nb_diagnostics=nb,
    )


def detecter_doublons(session: Session) -> list[GroupeDoublons]:
    """Groups of two or more probable duplicates, ordered by the lowest id of each group."""
    nombres = _compter_diagnostics(session)
    groupes: dict[str, list[MembreDoublon]] = {}
    for d in session.scalars(select(m.Diagnostiqueur).order_by(m.Diagnostiqueur.id)):
        cle = cle_doublon(d.raison_sociale, d.organisme_certificateur)
        if cle is not None:
            groupes.setdefault(cle, []).append(_membre(d, nombres.get(d.id, 0)))
    resultat = []
    for cle, membres in groupes.items():
        if len(membres) >= 2:
            cible = max(membres, key=lambda x: (x.nb_diagnostics, -x.id))
            resultat.append(GroupeDoublons(cle, membres, cible.id))
    return resultat


def _charger(
    session: Session, source_id: int, cible_id: int
) -> tuple[m.Diagnostiqueur, m.Diagnostiqueur]:
    if source_id == cible_id:
        raise ValueError("source et cible identiques")
    source = session.get(m.Diagnostiqueur, source_id)
    cible = session.get(m.Diagnostiqueur, cible_id)
    if source is None or cible is None:
        raise ValueError("diagnostiqueur introuvable")
    return source, cible


def _conflit(session: Session, diag: m.Diagnostic, cible_id: int) -> m.Diagnostic | None:
    """Diagnostic of the target with the same identity key as ``diag`` once moved."""
    return session.scalar(
        select(m.Diagnostic).where(
            m.Diagnostic.diagnostiqueur_id == cible_id,
            m.Diagnostic.bien_id == diag.bien_id,
            m.Diagnostic.type_diagnostic == diag.type_diagnostic,
            m.Diagnostic.date_visite == diag.date_visite,
        )
    )


def _diagnostics_de(session: Session, diagnostiqueur_id: int) -> list[m.Diagnostic]:
    stmt = select(m.Diagnostic).where(m.Diagnostic.diagnostiqueur_id == diagnostiqueur_id)
    return list(session.scalars(stmt.order_by(m.Diagnostic.id)))


def _a_completer(source: m.Diagnostiqueur, cible: m.Diagnostiqueur) -> list[str]:
    return [
        champ
        for champ in CHAMPS_COMPLETES
        if getattr(cible, champ) is None and getattr(source, champ) is not None
    ]


def apercu_fusion(session: Session, source_id: int, cible_id: int) -> ApercuFusion:
    """What merging ``source_id`` into ``cible_id`` would do. Changes nothing."""
    source, cible = _charger(session, source_id, cible_id)
    nombres = _compter_diagnostics(session)
    deplaces = fusionnes = 0
    for diag in _diagnostics_de(session, source.id):
        if _conflit(session, diag, cible.id) is None:
            deplaces += 1
        else:
            fusionnes += 1
    probable = cle_doublon(source.raison_sociale, source.organisme_certificateur) is not None and (
        cle_doublon(source.raison_sociale, source.organisme_certificateur)
        == cle_doublon(cible.raison_sociale, cible.organisme_certificateur)
    )
    avertissements = []
    if not probable:
        avertissements.append(
            "Raison sociale ou organisme différents : ce n'est pas un doublon probable."
        )
    if source.numero_certification != cible.numero_certification:
        avertissements.append(
            f"Le numéro de certification {source.numero_certification} disparaît "
            f"(conservé dans l'historique des fusions)."
        )
    return ApercuFusion(
        source=_membre(source, nombres.get(source.id, 0)),
        cible=_membre(cible, nombres.get(cible.id, 0)),
        doublon_probable=probable,
        diagnostics_deplaces=deplaces,
        diagnostics_fusionnes=fusionnes,
        champs_completes=_a_completer(source, cible),
        avertissements=avertissements,
    )


def fusionner_diagnostiqueurs(
    session: Session, source_id: int, cible_id: int, acteur: str, confirme: bool = False
) -> dict[str, int]:
    """Merge ``source_id`` into ``cible_id`` and record it in ``fusions`` so it can be undone.

    Raises :class:`FusionNonConfirmee` unless ``confirme`` is true (the administrator has seen
    :func:`apercu_fusion`). Returns the counts and ``fusion_id``."""
    if not confirme:
        raise FusionNonConfirmee("la fusion de diagnostiqueurs demande une confirmation")
    source, cible = _charger(session, source_id, cible_id)  # also checks both exist
    avant = fusions.capturer_etat(session, "diagnostiqueur", source_id, cible_id)

    deplaces = fusionnes = 0
    for diag in _diagnostics_de(session, source.id):
        conflit = _conflit(session, diag, cible.id)
        if conflit is None:
            diag.diagnostiqueur_id = cible.id
            deplaces += 1
        else:  # same identity key: keep the most recent report
            garde, abandonne = (
                (diag, conflit) if diag.rapport_id > conflit.rapport_id else (conflit, diag)
            )
            session.delete(abandonne)
            session.flush()
            garde.diagnostiqueur_id = cible.id
            fusionnes += 1
    session.flush()
    for champ in _a_completer(source, cible):
        setattr(cible, champ, getattr(source, champ))
    session.delete(source)
    journal(
        session,
        None,
        "fusion",
        acteur,
        f"diagnostiqueur n° {source_id} fusionné dans n° {cible_id} "
        f"({deplaces} déplacés, {fusionnes} fusionnés)",
    )
    session.flush()
    fusion = fusions.enregistrer_fusion(
        session, "diagnostiqueur", source_id, cible_id, avant, acteur
    )
    return {"deplaces": deplaces, "fusionnes": fusionnes, "fusion_id": fusion.id}
