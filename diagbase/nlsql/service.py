"""Orchestration of a query: translation → guard → read-only execution → audit log (SPEC §7).

Every attempt, accepted or refused, is written to the ``requetes`` table with its reason and
the domain asked. A question is asked about **one** domain (``domaine=``, real estate by
default): its view is the only one the guard allows, and its rules, value dictionary and
spelling variants are used (P3-2).
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import Engine, select
from sqlalchemy.orm import Session
from sqlglot import exp

from diagbase.config import Settings
from diagbase.models import RequeteJournal
from diagbase.nlsql.choix import DOMAINE_PAR_DEFAUT, domaine_questions, du_domaine
from diagbase.nlsql.dictionary import build_value_dictionary
from diagbase.nlsql.executor import ExecutionError, Resultat, run_query
from diagbase.nlsql.expert import ExpertError, Filtre, Tri, build_sql
from diagbase.nlsql.guard import check_sql
from diagbase.nlsql.translator import TraductionError, translate
from diagbase.nlsql.variantes import (
    FiltreTexte,
    close_values,
    nearest_values,
    text_filters,
    widen,
)
from diagbase.views import VIEW_NAME  # expert mode: real estate view only

log = logging.getLogger(__name__)

EXPERT_REFORMULATION = "Mode expert : filtres appliqués tels que saisis (sans IA)."


@dataclass
class Reponse:
    ok: bool
    sql: str | None
    reformulation: str | None
    source: str
    resultat: Resultat | None = None
    motif: str | None = None
    question: str | None = None
    variantes: list[dict[str, Any]] = field(default_factory=list)
    variantes_appliquees: list[dict[str, str]] = field(default_factory=list)
    valeurs_proches: list[dict[str, Any]] = field(default_factory=list)
    dictionnaire_genere_le: str | None = None
    requete_id: int | None = None
    execute_le: str | None = None
    domaine: str = DOMAINE_PAR_DEFAUT

    def as_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "ok": self.ok,
            "sql": self.sql,
            "reformulation": self.reformulation,
            "source": self.source,
        }
        if self.resultat is not None:
            out.update(self.resultat.as_dict())
        if self.motif:
            out["motif"] = self.motif
        out.update(
            question=self.question,
            variantes=self.variantes,
            variantes_appliquees=self.variantes_appliquees,
            valeurs_proches=self.valeurs_proches,
            dictionnaire_genere_le=self.dictionnaire_genere_le,
            requete_id=self.requete_id,
            execute_le=self.execute_le,
            domaine=self.domaine,
        )
        return out


def _dialect(engine: Engine) -> str:
    return "postgres" if engine.dialect.name == "postgresql" else "sqlite"


def _journaliser(
    session: Session, user_login: str, question: str | None, rep: Reponse, journaliser: bool
) -> None:
    """Stamp the answer and, if ``journaliser``, write it to the query log.

    With ``journaliser=False`` nothing is written: ``requete_id`` stays ``None``, so the answer
    can be neither replayed nor given feedback (used for anonymous visitors, issue #158).
    """
    rep.execute_le = datetime.now(UTC).isoformat(timespec="seconds")
    if not journaliser:
        return
    try:
        row = RequeteJournal(
            utilisateur=user_login,
            question=question,
            sql=rep.sql,
            accepte=rep.ok,
            motif_refus=rep.motif,
            nb_lignes=rep.resultat.nb_lignes if rep.resultat else None,
            domaine=rep.domaine,
        )
        session.add(row)
        session.commit()
        rep.requete_id = row.id
    except Exception:  # pragma: no cover - the answer must not be lost if the log fails
        session.rollback()
        log.exception("journalisation de la requête impossible")


def _guard_and_run(
    sql: str,
    reformulation: str | None,
    source: str,
    engine: Engine,
    settings: Settings,
    allow_main_connection_for_tests: bool,
    view: str,
) -> Reponse:
    garde = check_sql(sql, _dialect(engine), settings.sql_max_rows, view=view)
    if not garde.ok:
        return Reponse(
            ok=False,
            sql=sql,
            reformulation=reformulation,
            source=source,
            motif=f"Requête refusée par le garde-fou : {garde.motif}",
        )
    try:
        resultat = run_query(
            garde.sql,
            settings,
            engine,
            limite=garde.limite,
            allow_main_connection_for_tests=allow_main_connection_for_tests,
        )
    except ExecutionError as e:
        return Reponse(
            ok=False, sql=garde.sql, reformulation=reformulation, source=source, motif=str(e)
        )
    return Reponse(
        ok=True, sql=garde.sql, reformulation=reformulation, source=source, resultat=resultat
    )


def ask(
    session: Session,
    engine: Engine,
    question: str,
    user_login: str,
    settings: Settings,
    *,
    variantes_retenues: list[FiltreTexte] | None = None,
    journaliser: bool = True,
    domaine: str | None = None,
    allow_main_connection_for_tests: bool = False,
) -> Reponse:
    """Answer a French question; refusals are returned (not raised) and logged.

    ``domaine``: code of the domain asked (``None`` = real estate); its view, rules, value
    dictionary and variant columns are used. An unknown code raises
    :class:`~diagbase.nlsql.choix.DomaineInconnu` (nothing is logged).

    ``variantes_retenues``: ``None`` = nothing widened, close spellings are *proposed*;
    ``[]`` = exactly what was written (no proposal); a list = widen to those spellings.
    ``journaliser=False``: nothing is written to the query log (``requete_id`` is ``None``).
    """
    dom = domaine_questions(domaine)
    view = dom.view.name
    question = (question or "").strip()
    source = (settings.ai_provider or "mock").lower()
    dialect = _dialect(engine)
    dictionary: dict[str, Any] = {}
    try:
        dictionary = build_value_dictionary(session, questions=dom.questions, view=view)
        traduction = translate(
            question, dictionary, settings, dialect=dialect, questions=dom.questions, view=dom.view
        )
    except TraductionError as e:
        rep = Reponse(ok=False, sql=None, reformulation=None, source=source, motif=str(e))
    else:
        sql = traduction.sql
        filtres = text_filters(sql, dialect, dom.questions.variant_columns)
        if variantes_retenues:
            sql = widen(sql, dialect, variantes_retenues)
        rep = _guard_and_run(
            sql,
            traduction.reformulation,
            traduction.source,
            engine,
            settings,
            allow_main_connection_for_tests,
            view,
        )
        rep.variantes_appliquees = [
            {"colonne": v.colonne, "valeur": v.valeur} for v in variantes_retenues or []
        ]
        if rep.ok and variantes_retenues is None:
            rep.variantes = _propose(
                filtres, dictionary, engine, settings, allow_main_connection_for_tests, view
            )
        if rep.ok and rep.resultat is not None and rep.resultat.nb_lignes == 0:
            rep.valeurs_proches = [
                {"colonne": f.colonne, "valeur": f.valeur, "proches": nearest_values(dictionary, f)}
                for f in filtres
                if nearest_values(dictionary, f)
            ]
    rep.dictionnaire_genere_le = dictionary.get("genere_le")
    rep.question = question
    rep.domaine = dom.code
    _journaliser(session, user_login, question, rep, journaliser)
    return rep


def _propose(
    filtres: list[FiltreTexte],
    dictionary: dict[str, Any],
    engine: Engine,
    settings: Settings,
    allow_main: bool,
    view: str,
) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for f in filtres:
        for v in close_values(dictionary, f):
            count_sql = (
                exp.select(exp.Count(this=exp.Star()).as_("n"))
                .from_(view)
                .where(exp.column(f.colonne).eq(exp.Literal.string(v)))
                .sql(dialect=_dialect(engine))
            )
            garde = check_sql(count_sql, _dialect(engine), settings.sql_max_rows, view=view)
            n = None
            if garde.ok:
                try:
                    res = run_query(
                        garde.sql, settings, engine, allow_main_connection_for_tests=allow_main
                    )
                    n = int(res.lignes[0][0]) if res.lignes else 0
                except ExecutionError:
                    n = None
            out.append(
                {
                    "colonne": f.colonne,
                    "ecrit": f.valeur,
                    "valeur": v,
                    "nb_lignes": n,
                    "incluse_par_defaut": True,
                }
            )
    return out


class RejeuError(ValueError):
    pass


def rejouer(
    session: Session,
    engine: Engine,
    requete_id: int,
    user_login: str,
    is_admin: bool,
    settings: Settings,
    *,
    journaliser: bool = True,
    allow_main_connection_for_tests: bool = False,
) -> Reponse:
    """Re-run the *stored* SQL of an earlier query, without the AI: comparable results.

    The guard allows the view of the domain the query was asked about (``NULL`` = real estate).
    """
    row = session.get(RequeteJournal, requete_id)
    if row is None or (row.utilisateur != user_login and not is_admin):
        raise RejeuError(f"requête n° {requete_id} introuvable")
    if not row.accepte or not row.sql:
        raise RejeuError("seule une requête acceptée peut être rejouée")
    try:
        dom = domaine_questions(row.domaine)
    except ValueError as e:  # a domain removed from the registry since
        raise RejeuError(str(e)) from None
    rep = _guard_and_run(
        row.sql,
        f"Rejeu du SQL conservé de la requête n° {row.id}",
        "rejeu",
        engine,
        settings,
        allow_main_connection_for_tests,
        dom.view.name,
    )
    rep.question = row.question
    rep.domaine = dom.code
    _journaliser(session, user_login, f"[rejeu n° {row.id}] {row.question or ''}", rep, journaliser)
    return rep


def historique(
    session: Session,
    user_login: str,
    is_admin: bool,
    limite: int = 50,
    *,
    domaine: str | None = None,
) -> list[dict[str, Any]]:
    """Logged queries, newest first; ``domaine`` keeps those of one domain (``None`` = all).

    Each entry has its ``domaine`` (rows written before the choice existed: real estate).
    """
    q = select(RequeteJournal).order_by(RequeteJournal.id.desc()).limit(min(limite, 500))
    if not is_admin:
        q = q.where(RequeteJournal.utilisateur == user_login)
    if domaine is not None:
        q = q.where(du_domaine(RequeteJournal.domaine, domaine))
    return [
        {
            "id": r.id,
            "horodatage": r.horodatage.isoformat(timespec="seconds"),
            "utilisateur": r.utilisateur,
            "question": r.question,
            "sql": r.sql,
            "accepte": r.accepte,
            "motif_refus": r.motif_refus,
            "nb_lignes": r.nb_lignes,
            "domaine": r.domaine or DOMAINE_PAR_DEFAUT,
        }
        for r in session.scalars(q).all()
    ]


def run_expert(
    session: Session,
    engine: Engine,
    filtres: list[Filtre],
    user_login: str,
    settings: Settings,
    *,
    colonnes: list[str] | None = None,
    tri: list[Tri] | None = None,
    limite: int | None = None,
    journaliser: bool = True,
    allow_main_connection_for_tests: bool = False,
) -> Reponse:
    """Run an expert (filter-builder) query through the same guard; logged like ``ask``."""
    description = "[expert] " + "; ".join(
        f"{f.colonne} {f.operateur} {f.valeur!r}" for f in filtres
    )
    try:
        sql = build_sql(filtres, colonnes, tri, limite, dialect=_dialect(engine))
    except ExpertError as e:
        rep = Reponse(
            ok=False, sql=None, reformulation=EXPERT_REFORMULATION, source="expert", motif=str(e)
        )
    else:
        rep = _guard_and_run(
            sql,
            EXPERT_REFORMULATION,
            "expert",
            engine,
            settings,
            allow_main_connection_for_tests,
            VIEW_NAME,
        )
    rep.question = description
    _journaliser(session, user_login, description, rep, journaliser)
    return rep
