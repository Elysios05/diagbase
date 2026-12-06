"""Dictionary of the real values found in the queryable view (SPEC §7).

It is given to the AI (and used by the rule-based mock) so that generated filters use values
that actually exist (``'Valbrune'`` rather than ``'valbrune'``). It is capped in size so that
it always fits in a prompt.
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Any

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from diagbase.models import AliasDictionnaire
from diagbase.views import VIEW_NAME

# Columns whose distinct values are listed, in prompt order.
DICTIONARY_COLUMNS: tuple[str, ...] = (
    "type_diagnostic",
    "ville",
    "code_postal",
    "classe",
    "classe_ges",
    "type_bien",
    "diagnostiqueur",
    "verdict",
)
DATE_COLUMNS: tuple[str, ...] = ("date_visite", "date_validite")

MAX_VALUES_PER_COLUMN = 100
MAX_VALUE_LENGTH = 120


def _as_text(value: Any) -> str:
    if isinstance(value, datetime | date):
        return value.isoformat()[:10]
    return str(value)


def build_value_dictionary(
    session: Session, max_values: int = MAX_VALUES_PER_COLUMN
) -> dict[str, Any]:
    """Return ``{"valeurs": {col: [...]}, "dates": {...}, "tronque": [cols]}``.

    Column names are constants (never user input); values are read from the view only.
    """
    valeurs: dict[str, list[str]] = {}
    tronque: list[str] = []
    for col in DICTIONARY_COLUMNS:
        rows = session.execute(
            text(
                f"SELECT DISTINCT {col} FROM {VIEW_NAME} WHERE {col} IS NOT NULL "
                f"ORDER BY {col} LIMIT {int(max_values) + 1}"
            )
        ).all()
        values = [_as_text(r[0])[:MAX_VALUE_LENGTH] for r in rows if str(r[0]).strip()]
        if len(values) > max_values:
            values = values[:max_values]
            tronque.append(col)
        valeurs[col] = values
    dates: dict[str, str | None] = {}
    for col in DATE_COLUMNS:
        row = session.execute(text(f"SELECT MIN({col}), MAX({col}) FROM {VIEW_NAME}")).one()
        dates[f"{col}_min"] = _as_text(row[0]) if row[0] is not None else None
        dates[f"{col}_max"] = _as_text(row[1]) if row[1] is not None else None
    total = session.execute(text(f"SELECT COUNT(*) FROM {VIEW_NAME}")).scalar_one()
    return {
        "valeurs": valeurs,
        "alias": validated_aliases(session),
        "dates": dates,
        "nb_diagnostics": int(total),
        "tronque": tronque,
        "genere_le": datetime.now().isoformat(timespec="seconds"),
    }


def validated_aliases(session: Session) -> dict[str, dict[str, str]]:
    """Aliases accepted by an administrator: ``{column: {normalised term: real value}}``."""
    rows = session.scalars(
        select(AliasDictionnaire)
        .where(AliasDictionnaire.statut == "valide")
        .order_by(AliasDictionnaire.id)
    )
    out: dict[str, dict[str, str]] = {}
    for r in rows:
        out.setdefault(r.colonne, {})[r.terme] = r.valeur
    return out
