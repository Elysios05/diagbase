"""Spelling variants of a text filter, proposed *before* widening (never silently).

A question such as « DPE à Saint-Valbrune » may miss rows written « St-Valbrune ». The
service lists the close spellings found in the value dictionary with their row counts; the
reader chooses. ``variantes_retenues = []`` means "exactly what I wrote", which is not the
same as leaving the choice unset (suggestions are then shown, nothing is widened).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import sqlglot
from sqlglot import exp

# Variant-prone columns of the domain (moved in P1-7, re-exported until P1-10).
from diagbase.domaines.immobilier.questions import VARIANT_COLUMNS
from diagbase.normalisation import normalize_key, similarity

SIMILARITY_MIN = 0.8


@dataclass(frozen=True)
class FiltreTexte:
    colonne: str
    valeur: str


def text_filters(
    sql: str, dialect: str, columns: tuple[str, ...] = VARIANT_COLUMNS
) -> list[FiltreTexte]:
    """``colonne = 'littéral'`` conditions on variant-prone ``columns`` (the domain's
    ``QuestionSpec.variant_columns``; real estate by default)."""
    try:
        tree = sqlglot.parse_one(sql, read=dialect)
    except sqlglot.errors.ParseError:
        return []
    out: list[FiltreTexte] = []
    for eq in tree.find_all(exp.EQ):
        col, lit = eq.this, eq.expression
        if isinstance(lit, exp.Column):
            col, lit = lit, col
        if (
            isinstance(col, exp.Column)
            and isinstance(lit, exp.Literal)
            and lit.is_string
            and col.name in columns
        ):
            f = FiltreTexte(col.name, lit.this)
            if f not in out:
                out.append(f)
    return out


def close_values(dictionary: dict[str, Any], f: FiltreTexte, limit: int = 5) -> list[str]:
    """Dictionary values spelled differently from ``f.valeur`` but probably the same."""
    candidates = dictionary.get("valeurs", {}).get(f.colonne, [])
    key = normalize_key(f.valeur)
    scored = []
    for v in candidates:
        if v == f.valeur:
            continue
        s = 1.0 if normalize_key(v) == key else similarity(v, f.valeur)
        if s >= SIMILARITY_MIN:
            scored.append((s, v))
    return [v for _s, v in sorted(scored, key=lambda x: (-x[0], x[1]))[:limit]]


def nearest_values(dictionary: dict[str, Any], f: FiltreTexte, limit: int = 3) -> list[str]:
    """For an empty result: the closest existing values, whatever the score."""
    candidates = dictionary.get("valeurs", {}).get(f.colonne, [])
    ranked = sorted(candidates, key=lambda v: -similarity(v, f.valeur))
    return [v for v in ranked if v != f.valeur and similarity(v, f.valeur) > 0.3][:limit]


def widen(sql: str, dialect: str, retenues: list[FiltreTexte]) -> str:
    """Rewrite ``col = 'X'`` into ``col IN ('X', variants…)`` for the retained variants."""
    if not retenues:
        return sql
    tree = sqlglot.parse_one(sql, read=dialect)
    by_col: dict[str, list[str]] = {}
    for r in retenues:
        by_col.setdefault(r.colonne, []).append(r.valeur)

    def rewrite(node: exp.Expression) -> exp.Expression:
        if isinstance(node, exp.EQ):
            col, lit = node.this, node.expression
            if (
                isinstance(col, exp.Column)
                and isinstance(lit, exp.Literal)
                and lit.is_string
                and col.name in by_col
            ):
                values = [lit.this, *[v for v in by_col[col.name] if v != lit.this]]
                return exp.In(this=col.copy(), expressions=[exp.Literal.string(v) for v in values])
        return node

    return tree.transform(rewrite).sql(dialect=dialect)
