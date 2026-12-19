"""Generic bricks of the AI output schemas, shared by every domain (docs/domaines.md §2.1).

Absolute rules encoded here:
- every field is nullable: ``null`` when absent from the document;
- numbers are copied verbatim together with their *original* unit (``Mesure``);
- controlled vocabularies, anything else must be written ``AUTRE: <texte>``.

Leaf module: it imports nothing from the project, so a domain's schemas can import it
without any risk of an import cycle.
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from datetime import date
from typing import Annotated, Any

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field

AUTRE_RE = re.compile(r"^AUTRE: .+", re.DOTALL)


def vocabulary(*allowed: str) -> Callable[[str | None], str | None]:
    """Validator restricting a value to ``allowed`` or ``AUTRE: …``."""

    def check(value: str | None) -> str | None:
        if value is None or value in allowed or AUTRE_RE.match(value):
            return value
        raise ValueError(f"valeur hors vocabulaire {allowed!r} (utiliser 'AUTRE: …'): {value!r}")

    return check


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


def _number(value: Any) -> Any:
    """Accept '12,5', '1 250,0', '12.5' as written in French documents."""
    if isinstance(value, str):
        cleaned = value.replace("\u202f", "").replace("\u00a0", "").replace(" ", "")
        cleaned = cleaned.replace(",", ".")
        if re.fullmatch(r"[+-]?\d+(\.\d+)?", cleaned):
            return float(cleaned)
    return value


def _date(value: Any) -> Any:
    """Accept ISO and day-first dates (12/03/2024, 12.03.2024); impossible dates fail."""
    if isinstance(value, str):
        m = re.fullmatch(r"(\d{1,2})[/.-](\d{1,2})[/.-](\d{4})", value.strip())
        if m:
            day, month, year = (int(x) for x in m.groups())
            return date(year, month, day)  # ValueError on 31/02 -> validation error
    return value


Nombre = Annotated[float | None, BeforeValidator(_number)]
DateFr = Annotated[date | None, BeforeValidator(_date)]


class Mesure(Strict):
    """A number exactly as written in the document, with its original unit."""

    valeur: Nombre = None
    unite: str | None = None


#: JSON key of the document type code in every AI output, whatever the domain (it keeps its
#: historical name: it is stored in ``rapports.json_extrait``, docs/domaines.md §2.2).
TYPE_KEY = "type_diagnostic"


class CommonExtraction(Strict):
    """Fields every extraction carries, whatever the domain (base of the showcase schemas).

    A domain schema subclasses it and adds ``type_diagnostic: Literal["<CODE>"]`` and its own
    fields. The real estate schemas keep their own base (``ExtractionBase``), which declares
    the same four fields (tested)."""

    synthese: str | None = None
    niveau_confiance: float = Field(ge=0, le=1)
    extrait_justificatif: str
    alertes: list[str] = Field(default_factory=list)


#: Names of the fields of :class:`CommonExtraction`, in schema order.
COMMON_FIELDS: tuple[str, ...] = tuple(CommonExtraction.model_fields)


class StructureError(ValueError):
    """The AI output cannot be used (not JSON, or does not match the schema)."""


_FENCE_RE = re.compile(r"^```(?:json)?\s*|\s*```$", re.IGNORECASE)
_TRAILING_COMMA_RE = re.compile(r",\s*([}\]])")
_INVISIBLE = dict.fromkeys(map(ord, "\u200b\u200c\u200d\ufeff\u00a0"), " ")
_QUOTES = {ord("“"): '"', ord("”"): '"', ord("„"): '"'}


def loads_tolerant(raw: str) -> Any:
    """Parse an AI answer that should be JSON but may be wrapped in prose or code fences,
    use typographic quotes, invisible characters or trailing commas. A truncated answer
    (no closing brace) is still a structure error."""
    text = raw.strip().translate(_INVISIBLE)
    text = _FENCE_RE.sub("", text).strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end <= start:
        raise StructureError("aucun objet JSON complet dans la réponse (réponse tronquée ?)")
    candidate = _TRAILING_COMMA_RE.sub(r"\1", text[start : end + 1].translate(_QUOTES))
    try:
        return json.loads(candidate)
    except json.JSONDecodeError as exc:
        raise StructureError(f"JSON invalide : {exc}") from exc
