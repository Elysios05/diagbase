"""Interface: what a domain brings to the home page (issue #231).

Each domain fills one :class:`TableauSpec` in ``diagbase/domaines/<code>/tableau.py``; the
dashboard route reads it and knows nothing of invoices, leases or energy classes. Leaf module:
it imports no service, so that the domain modules can use it (docs/domaines.md §2.1).

Two rules hold for every figure: it is computed from **filed** documents only (a document in
review is not verified), and a missing value stays missing (``None``, counted in
``sans_valeur``), never a zero.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Literal

from sqlalchemy.orm import Session

# What the values of an indicator count or measure ("documents": a plain count).
Unite = Literal["documents", "€", "€/mois"]


@dataclass(frozen=True)
class Ligne:
    """One bar: a class, a verdict, a supplier..."""

    code: str
    libelle: str
    valeur: float | None  # None: no known value behind this line
    nombre: int  # documents the value was computed from


@dataclass(frozen=True)
class Indicateur:
    """The indicator of a domain, computed from its filed documents."""

    titre: str
    unite: Unite
    document: str  # "DPE versé": the sentence « Sur 1 DPE versé »
    documents: str  # "DPE versés"
    nb_documents: int  # filed documents looked at
    sans_valeur: int  # among them, those whose value is missing
    lignes: tuple[Ligne, ...]
    lignes_masquees: int = 0  # lines left out of a « first five » list
    chiffre: float | None = None  # headline figure, in ``unite``
    chiffre_libelle: str | None = None


@dataclass(frozen=True)
class Apercu:
    """What the priorities list shows of a document: read in it, **not verified yet**."""

    tiers: str | None = None
    montant: float | None = None  # euros


@dataclass(frozen=True)
class TableauSpec:
    types: tuple[str, ...]  # document types the indicator looks at
    indicateur: Callable[[Session], Indicateur]
    apercu: Callable[[dict[str, Any]], Apercu] | None = None  # from ``rapports.json_extrait``
