"""Expert mode: filter builder without AI (SPEC §7).

Columns are validated against :data:`diagbase.views.VIEW_COLUMNS`; values become escaped SQL
literals built with sqlglot (never raw string concatenation). The produced SQL goes through
the very same guard as AI-generated SQL (see :mod:`diagbase.nlsql.service`).
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Any, Literal

from pydantic import BaseModel, Field
from sqlglot import exp

from diagbase.views import VIEW_COLUMNS, VIEW_NAME

Operateur = Literal[
    "=",
    "!=",
    "<",
    "<=",
    ">",
    ">=",
    "contient",
    "commence_par",
    "est_vide",
    "n_est_pas_vide",
    "parmi",
]
OPERATEURS: tuple[str, ...] = (
    "=",
    "!=",
    "<",
    "<=",
    ">",
    ">=",
    "contient",
    "commence_par",
    "est_vide",
    "n_est_pas_vide",
    "parmi",
)

NUMERIC_COLUMNS = frozenset(
    {
        "diagnostic_id",
        "expire_dans_jours",
        "valeur",
        "emissions_ges",
        "nb_points_controle",
        "nb_anomalies",
        "niveau_confiance",
        "bien_id",
        "annee_construction",
        "surface",
        "rapport_id",
        "score_qualite",
    }
)
BOOLEAN_COLUMNS = frozenset({"est_valide", "resultat_binaire"})
DATE_COLUMNS = frozenset({"date_visite", "date_validite"})

DEFAULT_COLUMNS: tuple[str, ...] = (
    "diagnostic_id",
    "type_diagnostic",
    "date_visite",
    "date_validite",
    "est_valide",
    "expire_dans_jours",
    "verdict",
    "classe",
    "adresse",
    "code_postal",
    "ville",
    "lot",
    "type_bien",
    "diagnostiqueur",
)

LIKE_ESCAPE = "\\"


class ExpertError(ValueError):
    """Invalid expert query (unknown column, bad value…); message in French."""


class Filtre(BaseModel):
    colonne: str
    operateur: Operateur
    valeur: Any = None


class Tri(BaseModel):
    colonne: str
    sens: Literal["asc", "desc"] = "asc"


class RequeteExpert(BaseModel):
    filtres: list[Filtre] = Field(default_factory=list)
    colonnes: list[str] | None = None
    tri: list[Tri] | None = None
    limite: int | None = None


def check_column(name: str) -> str:
    if name not in VIEW_COLUMNS:
        raise ExpertError(f"Colonne inconnue : « {name} ».")
    return name


def column_type(name: str) -> str:
    if name in NUMERIC_COLUMNS:
        return "nombre"
    if name in BOOLEAN_COLUMNS:
        return "booleen"
    if name in DATE_COLUMNS:
        return "date"
    return "texte"


_TRUE = {"true", "vrai", "oui", "1", "yes"}
_FALSE = {"false", "faux", "non", "0", "no"}


def literal(column: str, value: Any) -> exp.Expression:
    """Typed, escaped SQL literal for ``value`` compared against ``column``."""
    kind = column_type(column)
    if value is None:
        return exp.Null()
    if kind == "booleen":
        if isinstance(value, bool):
            return exp.Boolean(this=value)
        low = str(value).strip().lower()
        if low in _TRUE:
            return exp.Boolean(this=True)
        if low in _FALSE:
            return exp.Boolean(this=False)
        raise ExpertError(f"Valeur booléenne attendue pour « {column} » : {value!r}.")
    if kind == "nombre":
        if isinstance(value, bool):
            raise ExpertError(f"Valeur numérique attendue pour « {column} » : {value!r}.")
        if isinstance(value, int | float):
            return exp.Literal.number(value)
        txt = str(value).strip().replace(",", ".")
        try:
            num: int | float = int(txt)
        except ValueError:
            try:
                num = float(txt)
            except ValueError as e:
                raise ExpertError(
                    f"Valeur numérique attendue pour « {column} » : {value!r}."
                ) from e
        return exp.Literal.number(num)
    if kind == "date":
        if isinstance(value, datetime | date):
            return exp.Literal.string(value.isoformat()[:10])
        txt = str(value).strip()
        try:
            date.fromisoformat(txt)
        except ValueError as e:
            raise ExpertError(
                f"Date attendue au format AAAA-MM-JJ pour « {column} » : {value!r}."
            ) from e
        return exp.Literal.string(txt)
    return exp.Literal.string(str(value))


def _like_pattern(value: Any, prefix: bool) -> exp.Expression:
    txt = str(value)
    for ch in (LIKE_ESCAPE, "%", "_"):
        txt = txt.replace(ch, LIKE_ESCAPE + ch)
    pattern = f"{txt}%" if prefix else f"%{txt}%"
    return exp.Literal.string(pattern.lower())


def _text_of(column: str) -> exp.Expression:
    col = exp.column(column)
    if column_type(column) == "texte":
        return exp.Lower(this=col)
    return exp.Lower(this=exp.Cast(this=col, to=exp.DataType.build("TEXT")))


def condition(f: Filtre) -> exp.Expression:
    """sqlglot condition for one filter."""
    name = check_column(f.colonne)
    col = exp.column(name)
    op = f.operateur
    if op == "est_vide":
        if column_type(name) == "texte":
            return exp.paren(exp.or_(col.is_(exp.Null()), col.eq(exp.Literal.string(""))))
        return col.is_(exp.Null())
    if op == "n_est_pas_vide":
        if column_type(name) == "texte":
            return exp.paren(
                exp.and_(exp.not_(col.is_(exp.Null())), col.neq(exp.Literal.string("")))
            )
        return exp.not_(col.is_(exp.Null()))
    if op == "parmi":
        values = f.valeur if isinstance(f.valeur, list | tuple) else [f.valeur]
        values = [v for v in values if v is not None and str(v) != ""]
        if not values:
            raise ExpertError(f"« parmi » demande au moins une valeur pour « {name} ».")
        return col.isin(*[literal(name, v) for v in values])
    if f.valeur is None or (isinstance(f.valeur, str) and f.valeur == "" and op != "="):
        raise ExpertError(f"Une valeur est requise pour le filtre « {name} {op} ».")
    if op in ("contient", "commence_par"):
        like = exp.Like(
            this=_text_of(name), expression=_like_pattern(f.valeur, op == "commence_par")
        )
        return exp.Escape(this=like, expression=exp.Literal.string(LIKE_ESCAPE))
    lit = literal(name, f.valeur)
    comparisons: dict[str, type[exp.Expression]] = {
        "=": exp.EQ,
        "!=": exp.NEQ,
        "<": exp.LT,
        "<=": exp.LTE,
        ">": exp.GT,
        ">=": exp.GTE,
    }
    return comparisons[op](this=col, expression=lit)


def build_sql(
    filtres: list[Filtre],
    colonnes: list[str] | None = None,
    tri: list[Tri] | None = None,
    limite: int | None = None,
    dialect: str = "postgres",
) -> str:
    """Build a SELECT on the view from filters; raises :class:`ExpertError` when invalid."""
    cols = [check_column(c) for c in (colonnes or DEFAULT_COLUMNS)]
    if len(set(cols)) != len(cols):
        cols = list(dict.fromkeys(cols))
    query = exp.select(*[exp.column(c) for c in cols]).from_(VIEW_NAME)
    conditions = [condition(f) for f in filtres]
    if conditions:
        query = query.where(exp.and_(*conditions), copy=False)
    for t in tri or []:
        query = query.order_by(
            exp.Ordered(this=exp.column(check_column(t.colonne)), desc=t.sens == "desc"),
            copy=False,
        )
    if limite is not None:
        if limite < 1:
            raise ExpertError("La limite doit être un entier positif.")
        query = query.limit(int(limite), copy=False)
    return query.sql(dialect=_dialect(dialect))


def _dialect(dialect: str) -> str:
    return "sqlite" if dialect == "sqlite" else "postgres"
