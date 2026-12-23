"""What a domain gives the quality engine and the review (docs/domaines.md §2.2).

Leaf module: it imports nothing from the project except the schema building blocks.

``Check``, ``Critere`` and ``Desaccord`` are the plain data classes of an evaluation; they
moved here from :mod:`diagbase.quality.engine` (P1-4a). ``CheckContext`` stays a
:class:`typing.Protocol`: it lists what the domain's reference checks may use, while the real
class (``quality.engine._Context``) needs the alias service, which this leaf module must not
import.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date
from typing import Any, Protocol

from pydantic import BaseModel
from sqlalchemy import Select, select
from sqlalchemy.orm import Session

from diagbase.extraction.champs import Mesure
from diagbase.models import PROVENANCE_CHARGEE


@dataclass
class Check:
    libelle: str
    ok: bool
    detail: str = ""
    neutralise: bool = False
    # Extracted fields this check is about (dotted paths); empty for older stored evaluations.
    champs: list[str] = field(default_factory=list)


@dataclass
class Critere:
    code: str
    libelle: str
    poids: int
    checks: list[Check] = field(default_factory=list)

    @property
    def applicable(self) -> bool:
        return bool(self.checks)

    @property
    def obtenu(self) -> float:
        """Points obtained; a criterion without any applicable check is *not applicable*
        (excluded from the total and renormalised), never a free full score."""
        if not self.checks:
            return 0.0
        return self.poids * sum(1 for c in self.checks if c.ok) / len(self.checks)


@dataclass
class Desaccord:
    champ: str
    valeur_ia: str | None
    valeur_reference: str | None
    critere: str
    message: str
    reference: str | None = None


class AliasAConfirmer(ValueError):
    """Raised by an alias guard (``QualitySpec.alias_guards``) when the alias needs an explicit
    confirmation with a reason. ``code`` is stable, so the interface can offer the
    confirmation; each domain subclasses it with its own code (P1-4b)."""

    code = "alias_a_confirmer"


class AliasLookup(Protocol):
    """Spelling learnt by humans (real class: ``quality.aliases.AliasIndex``)."""

    def canonical(self, champ: str, value: Any, count: bool = False) -> Any: ...


class CheckContext(Protocol):
    """What one evaluation gives the domain's reference checks (real class:
    ``quality.engine._Context``). Read-only properties, so that the real class may hold a
    more precise type (``AliasIndex``)."""

    @property
    def session(self) -> Session: ...

    @property
    def aliases(self) -> AliasLookup: ...

    def compare(
        self,
        critere: Critere,
        champ: str,
        ia: Any,
        ref: Any,
        equal: bool,
        reference: str | None = None,
    ) -> None: ...

    def same_text(self, champ: str, ia: Any, ref: Any) -> bool: ...

    def non_verifie(self, entite: str) -> None:
        """``entite`` (« diagnostiqueur », « fournisseur »…) could not be checked against a
        registry (empty, or the entity is absent from a registry learnt in review): no check
        is added, the evaluation says « non vérifié contre un registre » (issue #219)."""


# (label, field path, value, lower bound, upper bound) of one plausibility range.
Plausibility = tuple[str, str, float | None, float, float]
# (field path, measure as written, unit kind) of one measure to convert.
MeasureToCheck = tuple[str, Mesure | None, str]


@dataclass(frozen=True)
class QualitySpec:
    """The engine calls the domain in this order (same order as before P1-4a):
    ``blockers`` (after the required fields), ``consistency``, ``measures`` (unit checks),
    ``reference``, ``plausibility``. Every function appends in place or returns a list; the
    engine owns the criteria, the score, the penalties and the arbitration of identity
    fields (``alias_fields``)."""

    alias_fields: tuple[str, ...]  # identity fields: disagreement = human arbitration
    review_fields: tuple[str, ...]
    numeric_fields: dict[str, type]
    # field path -> parser of a value entered by hand in the review (P1-4b, not in §2.2):
    # returns the typed value, raises ValueError with a French message for the reviewer.
    # It replaces the generic ``numeric_fields`` check for that field.
    manual_entries: dict[str, Callable[[Any], Any]]
    field_labels: dict[str, str]  # "bien.ville" -> "ville du bien"
    units: dict[str, tuple[str, dict[str, float]]]  # kind -> (canonical unit, factors)
    # field path -> standard spelling (applied after the generic layout rule, see
    # ``normalisation.standardise_text``); only lossless rewrites, never a judgement call.
    standardisations: dict[str, Callable[[str], str]]
    # field path -> guard(variant, canonical, confirmation reason) -> reason to journal or
    # None; raises ``AliasAConfirmer`` when the alias needs an explicit confirmation (issue
    # #74). §2.2 had two arguments; the existing guard needs the reviewer's reason as well.
    alias_guards: dict[str, Callable[[str, str, str | None], str | None]]
    blockers: Callable[[BaseModel], list[str]]
    measures: Callable[[BaseModel], list[MeasureToCheck]]
    # (extraction, criterion, blocking errors, today). §2.2 had no date; the consistency
    # checks need it ("date de visite passée", P1-4a).
    consistency: Callable[[BaseModel, Critere, list[str], date], None]
    # (context, criterion, extraction, blocking errors). §2.2 had no blocking errors. An
    # empty registry is no longer blocking (issue #219): the domain calls
    # ``ctx.non_verifie`` and adds no check, so the criterion may become not applicable.
    reference: Callable[[CheckContext, Critere, BaseModel, list[str]], None]
    plausibility: Callable[[BaseModel, date], list[Plausibility]]
    # Registries the review may learn entities into (issue #219), and that the admin screen
    # lists, corrects and exports.
    registres: tuple[RegistreSpec, ...] = ()


# --- Reference registries: official, learnt, empty (issue #219) --------------------------

OFFICIEL = "officiel"  # at least one row loaded from the CSV file: only those rows count
APPRIS = "appris"  # no loaded row, rows learnt in review: compared, unknown = not checked
VIDE = "vide"  # no row at all: nothing can be checked


def etat_registre(session: Session, table: Any) -> str:
    """State of the registry held by ``table`` (an ORM class with ``ProvenanceReference``).

    A registry with loaded rows is the official one: learnt rows are then ignored, so an
    entity absent from the official registry stays suspicious whatever was learnt before."""
    if session.scalar(select(table.id).where(table.provenance == PROVENANCE_CHARGEE).limit(1)):
        return OFFICIEL
    if session.scalar(select(table.id).limit(1)):
        return APPRIS
    return VIDE


def lignes_registre(table: Any, etat: str) -> Select[Any]:
    """Rows to compare with: the loaded rows of an official registry, every row otherwise."""
    query = select(table)
    if etat == OFFICIEL:
        query = query.where(table.provenance == PROVENANCE_CHARGEE)
    return query


@dataclass(frozen=True)
class RegistreSpec:
    """One reference registry of a domain, as the review learns into it and the admin screen
    shows it (issue #219). Values are exchanged in the format of the CSV file."""

    code: str  # unique across domains: "diagnostiqueur", "bien", "fournisseur"
    libelle: str  # entity, in the « non vérifié » mention: "diagnostiqueur"
    titre: str  # heading of the admin screen: "Diagnostiqueurs certifiés"
    fichier: str  # CSV file of the loaded registry: "diagnostiqueurs.csv"
    table: Any  # ORM class (with ``ProvenanceReference``)
    cle: str  # identity column: "numero_certification"
    colonnes: tuple[str, ...]  # CSV columns, in the file's order
    # CSV row (strings) -> column values; raises ValueError (French message) on bad input.
    depuis_csv: Callable[[dict[str, str | None]], dict[str, Any]]
    vers_csv: Callable[[Any], dict[str, str]]  # row -> CSV row
    # Column values of the entity of a validated extraction to learn, or None (already in
    # the registry, or not enough to identify it). The key may be left out when ``prefixe``
    # is set: the review then names the entry « <prefixe><report id> ».
    a_apprendre: Callable[[Session, BaseModel, AliasLookup], dict[str, Any] | None]
    prefixe: str | None = None
