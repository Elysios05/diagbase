"""Combined answer (issue #220): figures from SQL, then the text of the documents SQL kept.

1. The question module answers the selection (:func:`diagbase.nlsql.service.ask`: translation,
   guard, read-only execution): this is the table.
2. The same filter, rewritten ``SELECT DISTINCT rapport_id …`` and checked by the same guard,
   gives the documents behind the table (:func:`documents_retenus`).
3. The passages are searched **only** in those documents, with the words of the question that
   are not criteria (:func:`termes_contenu`); words, plus meaning when the option is active
   (meaning never answers alone, see :mod:`diagbase.vecteurs`). At most two passages per
   document (:func:`diversifier`), so one long report does not hide the others.
4. With an AI key, a short answer is written from the table and the passages only (see
   :mod:`diagbase.assistant.redaction`); without one, the table and the passages are shown.

This module is a leaf of the assistant (the router imports it): no import of ``service``.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any

import sqlglot
from sqlalchemy import Engine
from sqlglot import exp
from sqlglot.errors import SqlglotError

from diagbase.assistant.texte import racines, termes_recherche
from diagbase.config import Settings
from diagbase.nlsql.choix import domaine_questions
from diagbase.nlsql.executor import ExecutionError, run_query
from diagbase.nlsql.guard import check_sql, normalize_dialect
from diagbase.nlsql.moteur import fold
from diagbase.nlsql.translator import translate_mock

NB_PASSAGES = 5
PAR_RAPPORT = 2
# Candidates asked to the search before keeping at most two per document.
CANDIDATS = NB_PASSAGES * 4
# Documents behind one table: the search is restricted to them (beyond, the list is cut).
MAX_DOCUMENTS = 500
COLONNE_RAPPORT = "rapport_id"

_MOT_RE = re.compile(r"\w+")


# --- Is it a combined question? ----------------------------------------------------------


def nb_conditions(sql: str) -> int:
    """Number of ``AND``-joined conditions of the ``WHERE`` (0 if none or unreadable)."""
    try:
        tree = sqlglot.parse_one(sql)
    except SqlglotError:
        return 0
    where = tree.args.get("where") if isinstance(tree, exp.Select) else None
    if where is None:
        return 0
    cond = where.this
    return len(list(cond.flatten())) if isinstance(cond, exp.And) else 1


def _litteraux(sql: str) -> str:
    """The values written in the ``WHERE`` (« DPE », « G », « Lyon »…), as one text."""
    try:
        tree = sqlglot.parse_one(sql)
    except SqlglotError:
        return ""
    where = tree.args.get("where") if isinstance(tree, exp.Select) else None
    if where is None:
        return ""
    return " ".join(str(lit.this) for lit in where.find_all(exp.Literal))


def _sans_mot(question: str, mot: str) -> str:
    """``question`` without the words whose folded form is ``mot``."""
    return _MOT_RE.sub(lambda m: " " if fold(m.group()) == mot else m.group(), question)


def termes_contenu(question: str, domaine: str | None, sql: str | None = None) -> str:
    """The words of ``question`` that ask about the *text* of the documents.

    A word is a criterion (and is not searched) when it is one of the values of the filter
    (« Lyon », « G »), when the reformulation of the filter uses it (« classés » → « classe
    énergie »), when it is the domain's noun (« diagnostics »), or when the SQL changes
    without it (« positifs », « combien »). ``sql`` is the filter really run (with the value
    dictionary); the rules of the domain without dictionary are used otherwise.
    """
    dom = domaine_questions(domaine)

    def traduire(texte: str) -> Any:
        return translate_mock(texte, {}, "sqlite", questions=dom.questions, view=dom.view)

    base = traduire(question)
    criteres = (
        racines(_litteraux(sql or base.sql))
        | racines(_litteraux(base.sql))
        | racines(base.reformulation or "")
        | racines(dom.questions.wording.noun)
    )
    kept = []
    for mot in termes_recherche(question).split():
        r = racines(mot)
        if not r or r <= criteres or mot in kept:
            continue
        if traduire(_sans_mot(question, mot)).sql != base.sql:
            continue
        kept.append(mot)
    return " ".join(kept)


def est_combinee(question: str, domaine: str | None, *, liste: bool) -> bool:
    """The question (already known to ask about the documents' text) also selects documents:
    the translator recognises a criterion, a count or list is asked (``liste``) or there are at
    least two criteria, and words are left to search once the criteria are removed."""
    dom = domaine_questions(domaine)
    t = translate_mock(question, {}, "sqlite", questions=dom.questions, view=dom.view)
    if not t.comprise or not (liste or nb_conditions(t.sql) >= 2):
        return False
    return bool(termes_contenu(question, domaine))


# --- Documents behind the table ----------------------------------------------------------


@dataclass
class Retenus:
    """The documents kept by the SQL filter, and which table lines come from each."""

    rapport_ids: list[int]
    # Lines of the table (from 1) of each document; empty when the table is an aggregate.
    lignes: dict[int, list[int]] = field(default_factory=dict)
    # More than ``MAX_DOCUMENTS`` documents: only the first ones are searched.
    tronque: bool = False


def sql_documents(sql: str, dialect: str, colonne_id: str | None) -> str | None:
    """``SELECT DISTINCT [colonne_id,] rapport_id FROM <view> WHERE <same filter>``.

    ``None`` when the query is not a plain filter of the view (grouped with a condition on the
    groups, a union, a sub-query…): its rows cannot be traced back to documents safely.
    """
    try:
        tree = sqlglot.parse_one(sql, read=normalize_dialect(dialect))
    except SqlglotError:
        return None
    if not isinstance(tree, exp.Select):
        return None
    # Keys renamed with a trailing underscore by recent sqlglot versions: both are read.
    if any(tree.args.get(k) for k in ("having", "with", "with_", "joins")):
        return None
    if tree.find(exp.Subquery):
        return None
    source = tree.args.get("from_") or tree.args.get("from")  # renamed by sqlglot 27
    if source is None or not isinstance(source.this, exp.Table):
        return None
    colonnes = [COLONNE_RAPPORT] if colonne_id is None else [colonne_id, COLONNE_RAPPORT]
    nouveau = exp.select(*colonnes).distinct().from_(source.this.copy())
    where = tree.args.get("where")
    if where is not None:
        nouveau = nouveau.where(where.this.copy())
    return nouveau.order_by(*colonnes).sql(dialect=normalize_dialect(dialect))


def _colonne_id(sql: str, colonnes: Sequence[str]) -> str | None:
    """The column that names one document per line (``rapport_id``, or an id such as
    ``diagnostic_id`` in first position), when the table lists rows rather than aggregates."""
    try:
        tree = sqlglot.parse_one(sql)
    except SqlglotError:
        return None
    if tree.find(exp.AggFunc) or tree.args.get("group"):
        return None
    if COLONNE_RAPPORT in colonnes:
        return None  # the table carries the document itself
    first = colonnes[0] if colonnes else ""
    return first if first.endswith("_id") else None


def documents_retenus(
    engine: Engine,
    settings: Settings,
    sql: str,
    view: str,
    colonnes: Sequence[str],
    lignes: Sequence[Sequence[Any]],
) -> Retenus | None:
    """Run the rewritten filter through the guard, read-only. ``None``: no safe way back to
    the documents (the caller shows the table alone)."""
    colonne_id = _colonne_id(sql, colonnes)
    requete = sql_documents(sql, engine.dialect.name, colonne_id)
    if requete is None:
        return None
    garde = check_sql(requete, engine.dialect.name, MAX_DOCUMENTS, view=view)
    if not garde.ok or garde.sql is None:
        return None
    try:
        res = run_query(garde.sql, settings, engine, limite=garde.limite)
    except ExecutionError:
        return None
    if colonne_id is None:
        ids = [int(r[0]) for r in res.lignes if r[0] is not None]
        par_entite: dict[Any, int] = {}
    else:
        ids = list(dict.fromkeys(int(r[1]) for r in res.lignes if r[1] is not None))
        par_entite = {r[0]: int(r[1]) for r in res.lignes if r[1] is not None}
    par_rapport: dict[int, list[int]] = {}
    if COLONNE_RAPPORT in colonnes or colonne_id is not None:
        i = colonnes.index(COLONNE_RAPPORT) if colonne_id is None else 0
        for n, row in enumerate(lignes, start=1):
            rid = row[i] if colonne_id is None else par_entite.get(row[i])
            if rid is not None:
                par_rapport.setdefault(int(rid), []).append(n)
    return Retenus(ids, par_rapport, res.tronque)


# --- Passages ----------------------------------------------------------------------------


def diversifier[T](passages: Sequence[T], nombre: int, par_rapport: int = PAR_RAPPORT) -> list[T]:
    """Best first, at most ``par_rapport`` passages of one document, ``nombre`` in all."""
    out: list[T] = []
    vus: dict[int, int] = {}
    for p in passages:
        rid = int(getattr(p, "rapport_id"))  # noqa: B009 - any passage type
        if vus.get(rid, 0) >= par_rapport:
            continue
        vus[rid] = vus.get(rid, 0) + 1
        out.append(p)
        if len(out) == nombre:
            break
    return out
