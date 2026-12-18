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

# The listed columns are the domain's (moved in P1-7, re-exported until P1-10).
from diagbase.domaines.immobilier.questions import (  # noqa: F401
    DATE_COLUMNS,
    DICTIONARY_COLUMNS,
    QUESTIONS,
)
from diagbase.models import AliasDictionnaire
from diagbase.nlsql.domaine import QuestionSpec
from diagbase.views import VIEW_NAME

MAX_VALUES_PER_COLUMN = 100
MAX_VALUE_LENGTH = 120


def _as_text(value: Any) -> str:
    if isinstance(value, datetime | date):
        return value.isoformat()[:10]
    return str(value)


def build_value_dictionary(
    session: Session,
    max_values: int = MAX_VALUES_PER_COLUMN,
    *,
    questions: QuestionSpec = QUESTIONS,
    view: str = VIEW_NAME,
) -> dict[str, Any]:
    """Return ``{"valeurs": {col: [...]}, "dates": {...}, "tronque": [cols]}``.

    Column names are constants of the domain (``questions``, never user input); values are
    read from the domain's ``view`` only (real estate by default).
    """
    valeurs: dict[str, list[str]] = {}
    tronque: list[str] = []
    for col in questions.dictionary_columns:
        rows = session.execute(
            text(
                f"SELECT DISTINCT {col} FROM {view} WHERE {col} IS NOT NULL "
                f"ORDER BY {col} LIMIT {int(max_values) + 1}"
            )
        ).all()
        values = [_as_text(r[0])[:MAX_VALUE_LENGTH] for r in rows if str(r[0]).strip()]
        if len(values) > max_values:
            values = values[:max_values]
            tronque.append(col)
        valeurs[col] = values
    dates: dict[str, str | None] = {}
    for col in questions.date_columns:
        row = session.execute(text(f"SELECT MIN({col}), MAX({col}) FROM {view}")).one()
        dates[f"{col}_min"] = _as_text(row[0]) if row[0] is not None else None
        dates[f"{col}_max"] = _as_text(row[1]) if row[1] is not None else None
    total = session.execute(text(f"SELECT COUNT(*) FROM {view}")).scalar_one()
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
