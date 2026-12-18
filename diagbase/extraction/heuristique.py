"""Former home of the mock reader, kept until P1-10 so that existing imports keep working.

Since P1-3b the reader is split in two (docs/domaines.md):

- :mod:`diagbase.extraction.lecture_mock`: the generic tools (dates, measures, OCR clean-up,
  coded rows, key/value :class:`~diagbase.extraction.lecture_mock.Document`, scan rules);
- ``diagbase/domaines/immobilier/extraction.py``: the real estate reader (labels, per-type
  readers, ``extract``), given to the core as ``ExtractionSpec.read_mock``.

The generic names are re-exported below. The real estate names (``extract``, ``LABELS``,
``Document``, ``VERDICT_SCALARS``, ``_dpe``…) are looked up on first access (module
``__getattr__``), so that loading this module never loads the domain registry.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from diagbase.extraction.lecture_mock import (
    BULLET_START,
    CHECKBOX,
    CODED_BULLET,
    COMPACT_SEGMENT,
    MOIS,
    NOISE_TOKEN,
    PUNCT_ONLY,
    UNREADABLE_KEY,
    UNREADABLE_VERDICT,
    _is_bullet,
    _merge_wrapped,
    clean_ocr,
    clean_value,
    fold,
    normalize_code,
    parse_date,
    parse_mesure,
    split_row,
)

__all__ = [
    "BULLET_START",
    "CHECKBOX",
    "CODED_BULLET",
    "COMPACT_SEGMENT",
    "MOIS",
    "NOISE_TOKEN",
    "PUNCT_ONLY",
    "UNREADABLE_KEY",
    "UNREADABLE_VERDICT",
    "_is_bullet",
    "_merge_wrapped",
    "clean_ocr",
    "clean_value",
    "fold",
    "normalize_code",
    "parse_date",
    "parse_mesure",
    "split_row",
]

if TYPE_CHECKING:
    from diagbase.domaines.immobilier.extraction import LABELS as LABELS
    from diagbase.domaines.immobilier.extraction import Document as Document
    from diagbase.domaines.immobilier.extraction import extract as extract
else:

    def __getattr__(name: str) -> Any:
        if name.startswith("__"):  # import machinery probes (``__path__``…): not a moved name
            raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
        from diagbase.domaines.immobilier import extraction

        try:
            return getattr(extraction, name)
        except AttributeError:
            raise AttributeError(f"module {__name__!r} has no attribute {name!r}") from None
