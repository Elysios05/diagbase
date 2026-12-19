"""Routing of the AI answer to the schema of its document type (SPEC §3).

The schema of a type is found through the domain registry (:func:`parse_extraction`,
:func:`json_schema_for`); the models live in each domain's ``schemas.py`` and the generic
schema bricks (``Strict``, ``vocabulary``, ``Nombre``, ``DateFr``, ``Mesure``, tolerant JSON)
in :mod:`diagbase.extraction.champs`. The registry is read inside the functions only.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, cast

from pydantic import ValidationError

from diagbase.extraction.champs import StructureError

if TYPE_CHECKING:
    from diagbase.domaines.immobilier.schemas import ExtractionBase


def parse_extraction(payload: dict[str, Any]) -> ExtractionBase:
    """Validate a raw extraction dict against the schema of its declared type."""
    from diagbase.domaines import all_types

    if not isinstance(payload, dict):
        raise StructureError("la sortie n'est pas un objet JSON")
    code = payload.get("type_diagnostic")
    document_type = all_types().get(str(code))
    if document_type is None:
        raise StructureError(f"type_diagnostic inconnu : {code!r}")
    try:
        validated = document_type.schema.model_validate(payload)
    except ValidationError as exc:
        raise StructureError(str(exc)) from exc
    # Phase 1: every registered type is a real estate model; phase 2 widens the return type.
    return cast("ExtractionBase", validated)


def json_schema_for(code: str) -> dict[str, Any]:
    """JSON schema of the AI answer for the document type ``code``."""
    from diagbase.domaines import all_types

    return all_types()[code].schema.model_json_schema()
