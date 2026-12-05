"""Shared contracts between teams (owned by the project lead).

Every team codes against these types and protocols. Changing anything here
requires a GitHub issue to the project lead (see CLAUDE.md).

Section numbers refer to docs/SPEC.md.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from enum import IntEnum, StrEnum
from typing import Protocol, runtime_checkable

from pydantic import BaseModel, ConfigDict, Field

# ---------------------------------------------------------------------------
# §4 Pipeline: states and transitions
# ---------------------------------------------------------------------------


class ReportStatus(StrEnum):
    DISCOVERED = "DISCOVERED"
    EXTRACTING = "EXTRACTING"
    EXTRACTED = "EXTRACTED"
    PARSED = "PARSED"
    VALIDATED = "VALIDATED"
    COMMITTED = "COMMITTED"
    ARCHIVED = "ARCHIVED"
    REVIEW_REQUIRED = "REVIEW_REQUIRED"
    REJECTED = "REJECTED"
    ERROR = "ERROR"


S = ReportStatus

#: Single source of truth for allowed transitions (§4). The pipeline must
#: refuse any transition not listed here.
ALLOWED_TRANSITIONS: dict[ReportStatus, frozenset[ReportStatus]] = {
    S.DISCOVERED: frozenset({S.EXTRACTING}),
    # EXTRACTING -> DISCOVERED: watchdog timeout.
    S.EXTRACTING: frozenset({S.EXTRACTED, S.DISCOVERED}),
    S.EXTRACTED: frozenset({S.PARSED, S.DISCOVERED, S.REVIEW_REQUIRED}),
    S.PARSED: frozenset({S.VALIDATED, S.DISCOVERED, S.REVIEW_REQUIRED}),
    S.VALIDATED: frozenset({S.COMMITTED, S.ERROR}),
    S.COMMITTED: frozenset({S.ARCHIVED}),
    S.REVIEW_REQUIRED: frozenset({S.PARSED, S.DISCOVERED, S.REJECTED}),
    # Terminal states. ERROR recovery is an open question (docs/agents/chef.md).
    S.ARCHIVED: frozenset(),
    S.REJECTED: frozenset(),
    S.ERROR: frozenset(),
}

QUALITY_THRESHOLD = 60
MAX_STRUCTURE_RETRIES = 3
MAX_DATA_RETRIES = 3


def can_transition(source: ReportStatus, target: ReportStatus) -> bool:
    return target in ALLOWED_TRANSITIONS[source]


# ---------------------------------------------------------------------------
# §2 Domain vocabulary
# ---------------------------------------------------------------------------


class Archetype(StrEnum):
    BINARY = "binary"  # asbestos, termites
    VALUE = "value"  # energy rating, lead, Carrez area
    COMPOSITE = "composite"  # electricity, gas (control points)


class ControlPointResult(StrEnum):
    COMPLIANT = "compliant"
    ANOMALY = "anomaly"
    NOT_VERIFIABLE = "not_verifiable"


# ---------------------------------------------------------------------------
# §8 Roles (checked server-side)
# ---------------------------------------------------------------------------


class Role(IntEnum):
    """Ordered: a higher role includes every right of the lower ones."""

    READER = 1
    REVIEWER = 2
    ADMIN = 3


DEFAULT_ROLE = Role.READER  # unknown account


# ---------------------------------------------------------------------------
# §3 Extraction output (envelope shared by every diagnostic type)
# ---------------------------------------------------------------------------


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class ExtractedControlPoint(_Strict):
    code: str
    label: str
    result: ControlPointResult
    comment: str | None = None
    location: str | None = None


class ExtractedMeasure(_Strict):
    parameter: str
    value: str  # copied verbatim from the PDF, never reformatted
    unit: str | None = None


class ExtractedProperty(_Strict):
    address: str | None = None
    postal_code: str | None = None
    city: str | None = None
    property_type: str | None = None
    construction_year: int | None = None
    surface: str | None = None
    lot: str | None = None
    cadastral_ref: str | None = None


class ExtractedAssessor(_Strict):
    company_name: str | None = None
    certification_number: str | None = None
    certifying_body: str | None = None


class ExtractedDiagnostic(_Strict):
    """One diagnostic. Absent data is None, never guessed (§3)."""

    diagnostic_type: str  # code from the `types_diagnostic` reference, or "AUTRE: ..."
    archetype: Archetype
    visit_date: date | None = None
    binary_result: bool | None = None
    value: str | None = None  # verbatim
    unit: str | None = None
    rating_class: str | None = None
    summary: str | None = None
    control_points: tuple[ExtractedControlPoint, ...] = ()
    measures: tuple[ExtractedMeasure, ...] = ()
    confidence: float = Field(ge=0.0, le=1.0)
    evidence_quote: str = Field(min_length=1)  # exact quote from the PDF


class ExtractionOutput(_Strict):
    property: ExtractedProperty
    assessor: ExtractedAssessor
    diagnostics: tuple[ExtractedDiagnostic, ...]
    alerts: tuple[str, ...] = ()


@dataclass(frozen=True)
class DocumentText:
    pages: tuple[str, ...]
    ocr_used: bool = False


@dataclass(frozen=True)
class ExtractionOutcome:
    """Either a valid output, or a structure error (counts as retry_structure)."""

    output: ExtractionOutput | None
    structure_error: str | None = None
    cost_estimate_eur: float = 0.0

    @property
    def ok(self) -> bool:
        return self.output is not None and self.structure_error is None


# ---------------------------------------------------------------------------
# §5 Quality engine
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class CriterionResult:
    name: str
    weight: int
    earned: float  # 0..weight


@dataclass(frozen=True)
class FieldDisagreement:
    field: str
    ai_value: str | None
    reference_value: str | None
    evidence_quote: str | None


@dataclass(frozen=True)
class QualityReport:
    score: int  # 0..100
    criteria: tuple[CriterionResult, ...]
    blocking_errors: tuple[str, ...] = ()
    disagreements: tuple[FieldDisagreement, ...] = ()

    @property
    def passes(self) -> bool:
        return self.score >= QUALITY_THRESHOLD and not self.blocking_errors


# ---------------------------------------------------------------------------
# §6 Learning review
# ---------------------------------------------------------------------------


class ReviewDecision(StrEnum):
    KEEP_REFERENCE_AND_ALIAS = "keep_reference_and_alias"
    KEEP_REFERENCE = "keep_reference"
    KEEP_AI_AND_ALIAS = "keep_ai_and_alias"
    KEEP_AI = "keep_ai"


@dataclass(frozen=True)
class ReviewOutcome:
    report_id: int
    new_status: ReportStatus
    propagated_count: int = 0  # "N other reports fixed thanks to your decision"
    propagation_error: str | None = None  # step 2 failed, step 1 still valid


# ---------------------------------------------------------------------------
# §7 Natural-language questions
# ---------------------------------------------------------------------------

ALLOWED_QUERY_VIEW = "v_diagnostics_complets"
MAX_QUERY_ROWS = 1000


@dataclass(frozen=True)
class GuardVerdict:
    allowed: bool
    sql: str | None = None  # normalised SQL with LIMIT enforced
    reason: str | None = None  # explanation shown to the user on refusal


@dataclass(frozen=True)
class Answer:
    understood: str  # AI's rephrasing of the question
    sql: str | None
    columns: tuple[str, ...] = ()
    rows: tuple[tuple[object, ...], ...] = ()
    incomplete_rows: int = 0  # rows with empty fields
    refusal: str | None = None


# ---------------------------------------------------------------------------
# Protocols (one owner team each)
# ---------------------------------------------------------------------------


@runtime_checkable
class LLMProvider(Protocol):
    """Owner: Extraction. Must have a deterministic mock (no network in tests)."""

    name: str

    def complete_json(self, system: str, prompt: str, json_schema: dict[str, object]) -> str: ...


@runtime_checkable
class TextExtractor(Protocol):
    """Owner: Extraction. Falls back to OCR when the PDF has no text."""

    def extract_text(self, pdf: bytes) -> DocumentText: ...


@runtime_checkable
class DiagnosticExtractor(Protocol):
    """Owner: Extraction."""

    def extract(self, document: DocumentText) -> ExtractionOutcome: ...


@runtime_checkable
class QualityScorer(Protocol):
    """Owner: Contrôle. Weights must total 100 (checked at startup)."""

    def score(self, output: ExtractionOutput) -> QualityReport: ...


@runtime_checkable
class ReviewService(Protocol):
    """Owner: Contrôle."""

    def decide(
        self, report_id: int, field: str, decision: ReviewDecision, reviewer: str
    ) -> ReviewOutcome: ...


@runtime_checkable
class SqlGuard(Protocol):
    """Owner: Questions. SELECT only, on ALLOWED_QUERY_VIEW only, LIMIT enforced."""

    def check(self, sql: str) -> GuardVerdict: ...


@runtime_checkable
class QuestionAnswerer(Protocol):
    """Owner: Questions."""

    def answer(self, question: str) -> Answer: ...


@dataclass(frozen=True)
class Transition:
    """Journal entry for a state change (§2 `journal`)."""

    report_id: int
    source: ReportStatus
    target: ReportStatus
    actor: str
    detail: str = ""
    extra: dict[str, object] = field(default_factory=dict)
