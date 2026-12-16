"""Contrôle: blockers, consistency, plausibility, reference, alias and review fields, labels,
units of the real estate domain.

Phase 1 (P1-1): data taken from the existing modules. Two kinds of exceptions:

* ``REVIEW_FIELDS`` and ``NUMERIC_FIELDS`` live in :mod:`diagbase.review.service`, a service
  that a domain must never import (it would create an import cycle as soon as the review
  reads the registry). They are copied here; a test checks both copies stay equal until
  P1-4b makes the review read them from the domain.
* The checks themselves (blockers, consistency, plausibility, comparison with the reference)
  are still written inside ``quality.engine.evaluate``. P1-4a moves them here, in the same
  order; until then the functions below only say so.
"""

from __future__ import annotations

from datetime import date

from pydantic import BaseModel

from diagbase.normalisation import standardise_text
from diagbase.quality.aliases import ALIAS_FIELDS
from diagbase.quality.domaine import (
    CheckContext,
    Critere,
    MeasureToCheck,
    Plausibility,
    QualitySpec,
)
from diagbase.quality.libelles import LIBELLES_CHAMPS
from diagbase.review.garde_alias import CHAMP_CADASTRE, verifier_alias_cadastre
from diagbase.unites import UNITS

REVIEW_FIELDS: tuple[str, ...] = (
    "type_diagnostic",
    "date_visite",
    "bien.adresse",
    "bien.code_postal",
    "bien.ville",
    "bien.lot",
    "bien.type_bien",
    "bien.annee_construction",
    "bien.surface",
    "bien.reference_cadastrale",
    "diagnostiqueur.raison_sociale",
    "diagnostiqueur.numero_certification",
    "diagnostiqueur.organisme_certificateur",
)

NUMERIC_FIELDS: dict[str, type] = {
    "bien.annee_construction": int,
    "resultat.nombre_unites_diagnostiquees": int,
    "date_visite": str,
}

MOVED_IN_P1_4A = "P1-4a : ce contrôle est encore écrit dans quality.engine.evaluate"


def standardise_ville(value: str) -> str:
    return standardise_text("bien.ville", value)


def standardise_cadastre(value: str) -> str:
    return standardise_text("bien.reference_cadastrale", value)


def garde_cadastre(variante: str, canonique: str, motif: str | None) -> str | None:
    """Two different well-formed parcels are not a spelling variant (issue #74)."""
    return verifier_alias_cadastre(CHAMP_CADASTRE, variante, canonique, motif)


def blockers(ex: BaseModel) -> list[str]:
    raise NotImplementedError(MOVED_IN_P1_4A)


def measures(ex: BaseModel) -> list[MeasureToCheck]:
    raise NotImplementedError(MOVED_IN_P1_4A)


def consistency(ex: BaseModel, crit: Critere, blocages: list[str]) -> None:
    raise NotImplementedError(MOVED_IN_P1_4A)


def reference(ctx: CheckContext, crit: Critere, ex: BaseModel) -> None:
    raise NotImplementedError(MOVED_IN_P1_4A)


def plausibility(ex: BaseModel, today: date) -> list[Plausibility]:
    raise NotImplementedError(MOVED_IN_P1_4A)


QUALITY = QualitySpec(
    alias_fields=ALIAS_FIELDS,
    review_fields=REVIEW_FIELDS,
    numeric_fields=NUMERIC_FIELDS,
    field_labels=LIBELLES_CHAMPS,
    units=UNITS,
    standardisations={
        "bien.ville": standardise_ville,
        "bien.reference_cadastrale": standardise_cadastre,
    },
    alias_guards={CHAMP_CADASTRE: garde_cadastre},
    blockers=blockers,
    measures=measures,
    consistency=consistency,
    reference=reference,
    plausibility=plausibility,
)
