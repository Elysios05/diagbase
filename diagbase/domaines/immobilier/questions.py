"""Questions: rules of the mock translator, examples, dictionary and expert columns.

Phase 1 (P1-1): taken from :mod:`diagbase.nlsql` without moving anything. The detectors are
the translator's ``_detect_*`` functions, in the order ``translate_mock`` calls them; P1-7
keeps the generic ones (cities, years, shape...) in the engine and moves the others here.
"""

from __future__ import annotations

from typing import Any, cast

from diagbase.nlsql import translator
from diagbase.nlsql.dictionary import DATE_COLUMNS, DICTIONARY_COLUMNS
from diagbase.nlsql.domaine import Analysis, QuestionSpec
from diagbase.nlsql.expert import DEFAULT_COLUMNS
from diagbase.nlsql.suggestions import QUESTIONS_TYPES

# ``cast`` only tells mypy that the analysis is the translator's own class (described by the
# ``Analysis`` protocol until P1-7 makes it public); it does nothing at run time.


def detect_types(a: Analysis, dictionary: dict[str, Any]) -> None:
    translator._detect_types(cast(translator._Analyse, a))


def detect_classes(a: Analysis, dictionary: dict[str, Any]) -> None:
    translator._detect_classes(cast(translator._Analyse, a))


def detect_cities(a: Analysis, dictionary: dict[str, Any]) -> None:
    translator._detect_cities(cast(translator._Analyse, a), dictionary)


def detect_place(a: Analysis, dictionary: dict[str, Any]) -> None:
    translator._detect_place(cast(translator._Analyse, a), dictionary)


def detect_validity(a: Analysis, dictionary: dict[str, Any]) -> None:
    translator._detect_validity(cast(translator._Analyse, a))


def detect_results(a: Analysis, dictionary: dict[str, Any]) -> None:
    translator._detect_results(cast(translator._Analyse, a))


def detect_years(a: Analysis, dictionary: dict[str, Any]) -> None:
    translator._detect_years(cast(translator._Analyse, a))


def detect_shape(a: Analysis, dictionary: dict[str, Any]) -> None:
    translator._detect_shape(cast(translator._Analyse, a))


QUESTIONS = QuestionSpec(
    subject="des diagnostics immobiliers",
    examples=QUESTIONS_TYPES,
    dictionary_columns=DICTIONARY_COLUMNS,
    date_columns=DATE_COLUMNS,
    expert_columns=DEFAULT_COLUMNS,
    detectors=(
        detect_types,
        detect_classes,
        detect_cities,
        detect_place,
        detect_validity,
        detect_results,
        detect_years,
        detect_shape,
    ),
    columns_for=translator._columns,
)
