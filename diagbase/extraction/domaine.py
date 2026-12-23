"""What a domain gives the extraction core (docs/domaines.md §2.2).

Leaf module: it imports nothing from the project, so a domain can import it without any
risk of an import cycle. The prompt, the schemas and the type detection read it (P1-3a), and
so do the mock reader, localisation and the verdict audit (P1-3b).

The fields after ``audited_levels`` are optional (empty by default, issue #172): a domain
whose documents need them (narrative reports, verdicts written as sentences, OCR gluing two
cells) fills them; the others give nothing.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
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
    # --- Optional (#172) ---------------------------------------------------------------------
    # Labels that only count when followed by a colon (abbreviations such as « Surf. »).
    compact_labels: frozenset[str] = frozenset()
    # Mock reader, wrapped bullets: a line starting with one of these is always glued to the
    # bullet above (« Observation : … »); a line starting with one of those never is (a
    # page footer such as « Document fictif … »).
    wrap_continuations: tuple[str, ...] = ()
    wrap_stops: tuple[str, ...] = ()
    # Localisation: labels of narrative reports, beside reading_labels (output field -> labels).
    extra_labels: dict[str, list[str]] = field(default_factory=dict)
    # Localisation: sentences a verdict is read from, (field, controlled value) -> sentences.
    verdict_phrases: dict[tuple[str, str], list[str]] = field(default_factory=dict)
    # Localisation: written forms that, found once in the whole document, can only be their
    # value (« maison »). Never a verdict word.
    self_evident: frozenset[str] = frozenset()
    # Localisation: output fields whose value is a controlled vocabulary (see written_forms).
    vocabulary_fields: frozenset[str] = frozenset()
    # Localisation: controlled values never preceded by a negation (« Non exposé » is not
    # « exposé »).
    negatable_values: frozenset[str] = frozenset()
    # Verdict audit: list name -> field the OCR may glue to the row key (« Conduit Chambre 2 »
    # for the material « Conduit » located in « Chambre 2 »): the row is then still paired.
    glued_fields: dict[str, str] = field(default_factory=dict)
    # Double reading (issue #217): fields read a second time, independently, when
    # ``DIAGBASE_DOUBLE_LECTURE`` is on; a disagreement sends the field to review with both
    # readings. A dotted path (« resultat.classe_energie », « total_ttc ») or the path of a
    # list of ``Domain.lists`` (« resultat.defaillances »: the verdict of each row, paired by
    # the row key). A path missing from a type's schema is skipped for that type.
    critical_fields: tuple[str, ...] = ()
