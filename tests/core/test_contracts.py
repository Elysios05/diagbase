from datetime import date

import pytest
from pydantic import ValidationError

from diagbase.core.contracts import (
    ALLOWED_TRANSITIONS,
    QUALITY_THRESHOLD,
    Archetype,
    CriterionResult,
    ExtractedAssessor,
    ExtractedDiagnostic,
    ExtractedProperty,
    ExtractionOutput,
    QualityReport,
    ReportStatus,
    Role,
    can_transition,
)


def test_every_status_has_a_transition_entry() -> None:
    assert set(ALLOWED_TRANSITIONS) == set(ReportStatus)


def test_transitions_follow_spec() -> None:
    s = ReportStatus
    assert can_transition(s.EXTRACTING, s.DISCOVERED)  # watchdog
    assert can_transition(s.REVIEW_REQUIRED, s.REJECTED)
    assert not can_transition(s.DISCOVERED, s.COMMITTED)
    assert not can_transition(s.COMMITTED, s.DISCOVERED)


def test_roles_are_ordered() -> None:
    assert Role.READER < Role.REVIEWER < Role.ADMIN


def _diag(**overrides: object) -> ExtractedDiagnostic:
    data: dict[str, object] = {
        "diagnostic_type": "DPE",
        "archetype": Archetype.VALUE,
        "visit_date": date(2026, 3, 1),
        "value": "212",
        "unit": "kWh/m²/an",
        "rating_class": "D",
        "confidence": 0.9,
        "evidence_quote": "Consommation : 212 kWh/m²/an",
    }
    data.update(overrides)
    return ExtractedDiagnostic.model_validate(data)


def test_extraction_output_roundtrip() -> None:
    out = ExtractionOutput(
        property=ExtractedProperty(city="Villefictive"),
        assessor=ExtractedAssessor(),
        diagnostics=(_diag(),),
    )
    assert ExtractionOutput.model_validate_json(out.model_dump_json()) == out


@pytest.mark.parametrize(
    "overrides",
    [{"confidence": 1.5}, {"evidence_quote": ""}, {"invented_field": "x"}],
)
def test_extraction_rejects_invalid(overrides: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        _diag(**overrides)


def test_quality_report_passes_only_above_threshold_without_blocking_errors() -> None:
    crit = (CriterionResult("presence", 100, QUALITY_THRESHOLD),)
    assert QualityReport(QUALITY_THRESHOLD, crit).passes
    assert not QualityReport(QUALITY_THRESHOLD - 1, crit).passes
    assert not QualityReport(100, crit, blocking_errors=("date manquante",)).passes
