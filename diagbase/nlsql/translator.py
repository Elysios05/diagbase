"""French question → SQL on ``v_diagnostics_complets`` (SPEC §7).

Two providers:

* ``mock`` — deterministic, offline, rule-based understanding of common French phrasings
  (diagnostic type, DPE classes, city, postcode, expiry window, validity, asbestos presence,
  anomalies, counts, group-by, partial address…). It always explains what it understood.
* ``litellm`` — an LLM receives the view schema, the dictionary of real values and strict
  rules, and must answer ``{"sql": …, "reformulation": …}``.

Whatever the provider, the SQL is *untrusted*: it always goes through
:func:`diagbase.nlsql.guard.check_sql` before execution. Generated SQL is kept portable
between PostgreSQL and SQLite (``expire_dans_jours`` / ``est_valide`` columns instead of
date functions).
"""

from __future__ import annotations

import json
import re
from typing import Any

from diagbase.config import Settings
from diagbase.domaines.contrat import ViewSpec

# Real estate rules, moved to the domain in P1-7: re-exported until P1-10.
from diagbase.domaines.immobilier.questions import (  # noqa: F401
    ABSENCE_RE,
    ANOMALY_RE,
    CLASS_LIST,
    CLASS_RE,
    GROUP_PATTERNS,
    NO_ANOMALY_RE,
    PRESENCE_RE,
    QUESTIONS,
    TYPE_BIEN_PATTERNS,
    TYPE_PATTERNS,
    UPPER_CLASS_LIST_RE,
)
from diagbase.domaines.immobilier.questions import columns_for as _columns  # noqa: F401
from diagbase.domaines.immobilier.vue import VIEW
from diagbase.nlsql.domaine import Analysis, QuestionSpec

# Generic engine, moved to :mod:`diagbase.nlsql.moteur` in P1-7: re-exported until P1-10.
from diagbase.nlsql.moteur import (  # noqa: F401
    ADDRESS_RE,
    CONSTRUCTION_RE,
    COUNT_RE,
    CP_RE,
    DEPT_RE,
    EXPIRY_RE,
    GENERAL_LIMIT,
    INVALID_RE,
    LOT_RE,
    NUM_WORDS,
    UNIT_DAYS,
    UNKNOWN_CITY_RE,
    VALID_RE,
    VISIT_YEAR_RE,
    Traduction,
    fold,
    translate_with,
)
from diagbase.nlsql.moteur import NUM as _NUM  # noqa: F401
from diagbase.nlsql.moteur import eq_or_in as _eq_or_in  # noqa: F401
from diagbase.nlsql.moteur import key as _key  # noqa: F401
from diagbase.nlsql.moteur import like_escape as _like_escape  # noqa: F401
from diagbase.nlsql.moteur import number as _number  # noqa: F401
from diagbase.nlsql.moteur import ou as _ou  # noqa: F401
from diagbase.nlsql.moteur import unit as _unit  # noqa: F401
from diagbase.nlsql.moteur import values_of as _values  # noqa: F401

_Analyse = Analysis  # former private name, until P1-10


class TraductionError(Exception):
    """The question could not be translated (provider failure, unusable answer)."""


def translate(
    question: str,
    dictionary: dict[str, Any],
    settings: Settings,
    dialect: str | None = None,
    *,
    questions: QuestionSpec = QUESTIONS,
    view: ViewSpec = VIEW,
) -> Traduction:
    """Translate a French question into SQL with the configured provider.

    ``questions`` and ``view`` are those of the domain asked (real estate by default).
    """
    if not question or not question.strip():
        raise TraductionError("La question est vide.")
    d = dialect or dialect_of(settings.database_url)
    provider = (settings.ai_provider or "mock").lower()
    if provider == "mock":
        return translate_mock(question, dictionary, d, questions=questions, view=view)
    if provider == "litellm":
        return translate_litellm(question, dictionary, settings, d, questions=questions, view=view)
    raise TraductionError(f"Fournisseur IA inconnu : « {settings.ai_provider} ».")


def dialect_of(url: str) -> str:
    return "postgres" if url.startswith("postgres") else "sqlite"


def translate_mock(
    question: str,
    dictionary: dict[str, Any],
    dialect: str,
    *,
    questions: QuestionSpec = QUESTIONS,
    view: ViewSpec = VIEW,
) -> Traduction:
    """Deterministic rule-based translation (no network), with the rules of ``questions``."""
    return translate_with(question, dictionary, dialect, questions, view.name)


# ======================================================================================
# LLM provider (litellm)

PROMPT_RULES = """Règles impératives :
1. Produis UNE seule requête SELECT, sur la vue {vue} UNIQUEMENT (aucune autre table, aucun
   schéma, aucune sous-requête vers une autre table).
2. Jamais d'INSERT/UPDATE/DELETE/DDL, ni de fonction système, ni de commentaire SQL.
3. SQL portable PostgreSQL ET SQLite : pas de fonction de date spécifique. Pour les échéances,
   utilise la colonne expire_dans_jours (ex. « expire dans 3 mois » →
   expire_dans_jours BETWEEN 0 AND 90) ; pour la validité, est_valide = TRUE / FALSE.
   Pour une recherche de texte partielle : LOWER(colonne) LIKE '%texte en minuscules%'.
4. Utilise les valeurs EXACTES du dictionnaire ci-dessous (villes, types, classes…).
5. Si la question demande un nombre, utilise COUNT(*) AS nombre (avec GROUP BY si « par … »).
6. Ajoute toujours un LIMIT (au plus {limite}).
7. N'invente rien : si la question est ambiguë, choisis l'interprétation la plus prudente et
   dis-le dans la reformulation.
Réponds UNIQUEMENT par un objet JSON : {{"sql": "...", "reformulation": "..."}} où
« reformulation » explique en une ou deux phrases, en français, ce que tu as compris."""


def system_prompt(
    dictionary: dict[str, Any],
    dialect: str,
    max_rows: int = 500,
    *,
    questions: QuestionSpec = QUESTIONS,
    view: ViewSpec = VIEW,
) -> str:
    colonnes = "\n".join(f"- {name} : {desc}" for name, desc in view.columns.items())
    dico = json.dumps(dictionary, ensure_ascii=False, default=str)
    if len(dico) > 12000:
        dico = dico[:12000] + "…"
    moteur = "PostgreSQL" if dialect == "postgres" else "SQLite"
    return (
        f"Tu traduis des questions en français sur {questions.subject} en SQL.\n"
        f"Base cible : {moteur} (le SQL doit aussi fonctionner sur l'autre moteur).\n\n"
        f"Vue autorisée : {view.name}\nColonnes :\n{colonnes}\n\n"
        f"Dictionnaire des valeurs réelles (JSON) :\n{dico}\n"
        "(« alias » : mots que les utilisateurs emploient pour une valeur réelle, validés ; "
        "utilise la valeur réelle.)\n\n" + PROMPT_RULES.format(vue=view.name, limite=max_rows)
    )


def _extract_json(content: str) -> dict[str, Any]:
    text = content.strip()
    fence = re.search(r"```(?:json)?\s*(.*?)```", text, re.S)
    if fence:
        text = fence.group(1).strip()
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        start, end = text.find("{"), text.rfind("}")
        if start < 0 or end <= start:
            raise TraductionError(
                "La réponse de l'IA n'est pas un objet JSON exploitable."
            ) from None
        try:
            data = json.loads(text[start : end + 1])
        except json.JSONDecodeError as e:
            raise TraductionError("La réponse de l'IA n'est pas un JSON valide.") from e
    if not isinstance(data, dict):
        raise TraductionError("La réponse de l'IA n'est pas un objet JSON.")
    return data


def translate_litellm(
    question: str,
    dictionary: dict[str, Any],
    settings: Settings,
    dialect: str,
    *,
    questions: QuestionSpec = QUESTIONS,
    view: ViewSpec = VIEW,
) -> Traduction:
    import litellm

    messages = [
        {
            "role": "system",
            "content": system_prompt(
                dictionary, dialect, settings.sql_max_rows, questions=questions, view=view
            ),
        },
        {"role": "user", "content": question.strip()},
    ]
    try:
        response = litellm.completion(
            model=settings.ai_model,
            messages=messages,
            temperature=settings.ai_temperature,
            timeout=settings.ai_timeout_s,
        )
        content = response.choices[0].message.content or ""
    except Exception as e:
        raise TraductionError(
            f"Le service d'IA n'a pas pu traduire la question ({type(e).__name__})."
        ) from e
    data = _extract_json(str(content))
    sql = data.get("sql")
    if not isinstance(sql, str) or not sql.strip():
        raise TraductionError("L'IA n'a pas fourni de requête SQL.")
    reformulation = data.get("reformulation")
    if not isinstance(reformulation, str) or not reformulation.strip():
        reformulation = "(L'IA n'a pas fourni de reformulation.)"
    return Traduction(sql=sql.strip(), reformulation=reformulation.strip(), source="litellm")
