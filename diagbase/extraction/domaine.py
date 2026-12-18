"""What a domain gives the extraction core (docs/domaines.md §2.2).

Leaf module: it imports nothing from the project, so a domain can import it without any
risk of an import cycle. Since P1-3a the prompt, the schemas and the type
detection read it; the mock reader, localisation and the verdict audit follow in P1-3b.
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
    # Examples quoted in absolute rule 2 (« Ne déduis jamais un verdict… (par exemple : …) »).
    deduction_examples: str
    # Examples quoted in absolute rule 6 (« Un verdict (…) illisible ou ambigu… »).
    verdict_examples: str
    instructions: dict[str, str]  # type code -> per-type instruction
    rules: tuple[DetectionRule, ...]
    excluded: tuple[str, ...]  # phrases removed before detection
    read_mock: Callable[[str, str, bool], dict[str, Any]]  # (text, type code, ocr) -> payload
    reading_labels: dict[str, list[str]]  # mock reader labels, reused by localisation
    field_labels: dict[str, str]  # output field -> key of reading_labels
    written_forms: dict[str, list[str]]  # controlled value -> how documents write it
    # Numeric levels under "resultat" audited like verdicts (a wrong level is a wrong
    # decision) but without a vocabulary: Domain.verdicts holds the vocabulary verdicts only.
    audited_levels: tuple[str, ...] = ()
