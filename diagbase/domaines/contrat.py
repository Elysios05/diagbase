"""The contract of a domain (docs/domaines.md §2.2).

A *domain* (real estate diagnostics, supplier invoices...) only brings data (document types,
fields, labels, patterns) and a few short functions. Everything is described with frozen
dataclasses: plain values, built once by hand in ``diagbase/domaines/<code>/__init__.py``.
``frozen=True`` makes an accidental change at run time an error.

What each team expects from a domain is declared in that team's folder (``*/domaine.py``);
this module only assembles those pieces.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from pydantic import BaseModel
from sqlalchemy.orm import Session

from diagbase.benchmark_domaine import BenchmarkSpec
from diagbase.demo.domaine import DemoSpec
from diagbase.extraction.domaine import ExtractionSpec
from diagbase.nlsql.domaine import QuestionSpec
from diagbase.pipeline.domaine import CommitSpec
from diagbase.quality.domaine import QualitySpec
from diagbase.referentiel import Archetype, ValidityRule


@dataclass(frozen=True)
class ListSpec:
    """A list of rows inside ``resultat`` (control points, materials, risks...)."""

    key: str  # pairing key of a row: "code", "materiau"
    verdict: str | None  # verdict field of a row: "resultat", "exposition"; None if none


@dataclass(frozen=True)
class DocumentType:
    # The code is stored under the JSON key ``type_diagnostic`` for every domain (renaming it
    # would need a data migration): read it as « document type code ».
    code: str  # unique across all domains: "DPE", "FACTURE", "CT_PERIODIQUE"
    libelle: str  # "Diagnostic de performance énergétique"
    libelle_court: str  # badges and filters: "DPE", "Amiante"
    archetype: Archetype  # binaire | valeur | composite
    schema: type[BaseModel]  # AI output model for this type
    champs_obligatoires: tuple[str, ...]
    champ_date: str  # date that anchors the document: "date_visite", "date_facture"
    unite_canonique: str | None = None
    validite: ValidityRule | None = None


@dataclass(frozen=True)
class ViewSpec:
    name: str  # "v_diagnostics_complets", "v_factures"
    columns: dict[str, str]  # column -> French description given to the AI
    sql: Callable[[str, int], str]  # (dialect, version) -> CREATE VIEW ...; versions are frozen
    version: int


@dataclass(frozen=True)
class ReferenceSpec:
    load: Callable[[Session, Path], dict[str, int]]  # CSV directory -> rows loaded per table
    is_loaded: Callable[[Session], bool]  # fail closed when empty


@dataclass(frozen=True)
class Domain:
    code: str  # "immobilier"
    libelle: str  # "Diagnostics immobiliers"
    types: tuple[DocumentType, ...]
    lists: dict[str, ListSpec]  # declared once, used by reader, localisation, quality, benchmark
    verdicts: tuple[str, ...]  # scalar verdict paths under "resultat"
    extraction: ExtractionSpec
    quality: QualitySpec
    commit: CommitSpec
    view: ViewSpec
    column_labels: dict[str, str]  # Interface: French headings of the view columns
    questions: QuestionSpec
    reference: ReferenceSpec
    demo: DemoSpec
    benchmark: BenchmarkSpec
