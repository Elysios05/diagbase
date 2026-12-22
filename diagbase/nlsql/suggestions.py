"""Live suggestions while the user types (issue #42). No AI, no network, no SQL of its own.

The caller passes the value dictionary (``build_value_dictionary``), ideally cached, so a call
is a few string comparisons in memory. Matching ignores case and accents.
"""

from __future__ import annotations

import re
import unicodedata
from typing import Any, TypedDict

from sqlalchemy.orm import Session

from diagbase.domaines.immobilier.questions import QUESTIONS
from diagbase.nlsql.choix import domaine_questions
from diagbase.nlsql.dictionary import build_value_dictionary
from diagbase.nlsql.domaine import QuestionSpec

MIN_FRAGMENT = 2
DEFAULT_LIMIT = 8


class Suggestion(TypedDict):
    """One proposal. ``remplacement`` is the full new input text if the user accepts it."""

    type: str  # "valeur" | "alias" | "question"
    texte: str  # what to display
    colonne: str | None  # dictionary column for values and aliases
    remplacement: str  # new content of the input field


def normaliser(texte: str) -> str:
    """Lower-case, accent-free, single-spaced text used for comparisons only."""
    decomp = unicodedata.normalize("NFKD", texte)
    sans_accents = "".join(c for c in decomp if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", sans_accents.casefold()).strip()


def _mots(norm: str) -> list[str]:
    return [w for w in re.split(r"[^a-z0-9]+", norm) if w]


def _rang(norm_cible: str, fragment: str) -> int | None:
    """0 = starts with the fragment, 1 = a word starts with it, None = no match."""
    if norm_cible.startswith(fragment):
        return 0
    if any(w.startswith(fragment) for w in _mots(norm_cible)):
        return 1
    return None


def suggerer(
    session: Session | None,
    debut: str,
    limite: int = DEFAULT_LIMIT,
    dictionnaire: dict[str, Any] | None = None,
    *,
    questions: QuestionSpec = QUESTIONS,
    domaine: str | None = None,
) -> list[Suggestion]:
    """Return at most ``limite`` suggestions for the text typed so far.

    * values (and validated aliases) are matched on the **last word** typed; accepting one
      replaces that word;
    * example questions are matched on the whole text (every typed word must start a word of
      the question).

    Pass ``dictionnaire`` to avoid any database access (``session`` may then be ``None``).
    ``questions`` gives the example questions (and dictionary columns) of the domain;
    ``domaine`` (a code of the registry) takes them, its view and its aliases from that domain
    instead (:class:`~diagbase.nlsql.choix.DomaineInconnu` if unknown). The ``{ville}``
    placeholder of an example is filled from the domain's ``city_column``.
    Returns ``[]`` for a fragment shorter than 2 characters. Order: values, aliases, questions,
    each best match first, then alphabetical.
    """
    view, code = None, None
    if domaine is not None:
        dom = domaine_questions(domaine)
        questions, view, code = dom.questions, dom.view.name, dom.code
    if limite <= 0:
        return []
    texte = debut.strip()
    mots_saisis = _mots(normaliser(texte))
    if not mots_saisis or len(mots_saisis[-1]) < MIN_FRAGMENT:
        return []
    if dictionnaire is None:
        if session is None:
            raise ValueError("session ou dictionnaire requis")
        if view is not None and code is not None:
            dictionnaire = build_value_dictionary(
                session, questions=questions, view=view, domaine=code
            )
        else:
            dictionnaire = build_value_dictionary(session, questions=questions)

    fragment = mots_saisis[-1]
    # Input without its last word, to build the replacement text.
    prefixe = re.sub(r"\S*$", "", debut.rstrip())

    valeurs: list[tuple[int, str, Suggestion]] = []
    vus: set[tuple[str, str]] = set()
    for colonne, liste in dictionnaire.get("valeurs", {}).items():
        for valeur in liste:
            rang = _rang(normaliser(valeur), fragment)
            if rang is not None and (colonne, valeur) not in vus:
                vus.add((colonne, valeur))
                valeurs.append((rang, valeur, _valeur("valeur", valeur, colonne, prefixe, valeur)))
    alias: list[tuple[int, str, Suggestion]] = []
    for colonne, termes in dictionnaire.get("alias", {}).items():
        for terme, valeur in termes.items():
            rang = _rang(normaliser(terme), fragment)
            if rang is not None:
                libelle = f"{terme} → {valeur}"
                alias.append((rang, terme, _valeur("alias", libelle, colonne, prefixe, valeur)))

    city = questions.city_column
    villes = dictionnaire.get("valeurs", {}).get(city, []) if city else []
    ville_exemple = next((v for v in villes if normaliser(v).startswith(fragment)), None)
    exemples: list[tuple[int, str, Suggestion]] = []
    for modele in questions.examples:
        if "{ville}" in modele:
            if ville_exemple is None:
                continue
            question = modele.format(ville=ville_exemple)
        else:
            question = modele
        mots_q = _mots(normaliser(question))
        if all(any(w.startswith(m) for w in mots_q) for m in mots_saisis):
            rang = 0 if normaliser(question).startswith(normaliser(texte)) else 1
            exemples.append(
                (
                    rang,
                    question,
                    {
                        "type": "question",
                        "texte": question,
                        "colonne": None,
                        "remplacement": question,
                    },
                )
            )

    out: list[Suggestion] = []
    for groupe in (valeurs, alias, exemples):
        out.extend(s for _, _, s in sorted(groupe, key=lambda t: (t[0], t[1].casefold())))
    return out[:limite]


def _valeur(genre: str, texte: str, colonne: str, prefixe: str, valeur: str) -> Suggestion:
    return {
        "type": genre,
        "texte": texte,
        "colonne": colonne,
        "remplacement": f"{prefixe}{valeur}",
    }
