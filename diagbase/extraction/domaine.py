"""What a domain gives the extraction core (docs/domaines.md §2.2).

Leaf module: it imports nothing from the project, so a domain can import it without any
risk of an import cycle. Phase 1 (P1-1) only declares the contract; the extraction core
starts reading it in P1-3a / P1-3b.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class DetectionRule:
    """One pattern of type detection, matched on folded text (no accents, lower case)."""

    pattern: str
    type_code: str
    weight: int  # >= 10: a report title, not an incidental mention


@dataclass(frozen=True)
class ExtractionSpec:
    intro: str  # first line of the system prompt
    verdict_examples: str  # examples quoted in the absolute rules of the prompt
    instructions: dict[str, str]  # type code -> per-type instruction
    rules: tuple[DetectionRule, ...]
    excluded: tuple[str, ...]  # phrases removed before detection
    read_mock: Callable[[str, str, bool], dict[str, Any]]  # (text, type code, ocr) -> payload
    reading_labels: dict[str, list[str]]  # mock reader labels, reused by localisation
    field_labels: dict[str, str]  # output field -> key of reading_labels
    written_forms: dict[str, list[str]]  # controlled value -> how documents write it
