"""Short written answer from the sources only, when an AI key is configured.

The AI receives numbered sources and must end every sentence with its citation(s) ``[n]``.
Whatever it returns is checked here: a sentence without a valid citation is **removed**; if
nothing is left, the caller falls back to showing the sources themselves.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Protocol

from diagbase.config import Settings


@dataclass(frozen=True)
class SourceNumerotee:
    numero: int
    titre: str
    texte: str


@dataclass(frozen=True)
class TableauNumerote:
    """The table of a combined answer (issue #220), as the AI sees it: lines ``L1``, ``L2``…"""

    colonnes: list[str]
    lignes: list[list[object]]
    # Lines of the whole result (``lignes`` may be its first ones only).
    total: int


class Redacteur(Protocol):
    def __call__(
        self,
        question: str,
        sources: list[SourceNumerotee],
        tableau: TableauNumerote | None = None,
    ) -> str: ...


@dataclass
class Phrase:
    texte: str
    citations: list[int] = field(default_factory=list)
    # Lines of the table cited (``[L2]``), combined answers only.
    lignes: list[int] = field(default_factory=list)


CITATION_RE = re.compile(r"\[((?:L\s*)?\d+(?:\s*,\s*(?:L\s*)?\d+)*)\]", re.I)
SENTENCE_RE = re.compile(r"[^.!?…]+(?:[.!?…]+|$)(?:\s*\[[\dLl,\s]+\])*")


def phrases_citees(texte: str, nb_sources: int, nb_lignes: int = 0) -> tuple[list[Phrase], int]:
    """Split ``texte`` into sentences and keep those citing an existing source (``[2]``) or,
    for a combined answer, an existing line of the table (``[L3]``, ``nb_lignes`` lines).

    Returns the kept sentences (citation marks removed from the text) and the number of
    sentences removed.
    """
    kept: list[Phrase] = []
    removed = 0
    for brut in SENTENCE_RE.findall(" ".join(texte.split())):
        brut = brut.strip()
        if not brut:
            continue
        nums: list[int] = []
        lignes: list[int] = []
        for group in CITATION_RE.findall(brut):
            for n in group.split(","):
                n = n.strip()
                if n[0] in "Ll":
                    v = int(n[1:].strip())
                    if 1 <= v <= nb_lignes and v not in lignes:
                        lignes.append(v)
                else:
                    v = int(n)
                    if 1 <= v <= nb_sources and v not in nums:
                        nums.append(v)
        sans = " ".join(CITATION_RE.sub("", brut).split())
        sans = re.sub(r"\s+([.!?…,;:])", r"\1", sans)
        if (nums or lignes) and re.search(r"\w", sans):
            kept.append(Phrase(sans, nums, lignes))
        else:
            removed += 1
    return kept, removed


SYSTEM_PROMPT = """Tu es l'assistant de DiagBase (diagnostics immobiliers, factures, baux, contrôles
techniques).
Réponds en français, en 1 à 4 phrases courtes, UNIQUEMENT à partir des sources numérotées.
Termine CHAQUE phrase par la ou les sources utilisées, au format [1] ou [1, 2].
N'ajoute rien qui ne figure pas dans les sources ; ne déduis aucun résultat absent.
Si les sources ne répondent pas à la question, réponds exactement : AUCUNE_REPONSE"""

SYSTEM_PROMPT_COMBINE = """Tu es l'assistant de DiagBase (diagnostics immobiliers, factures, baux,
contrôles techniques).
Tu reçois un TABLEAU (résultat vérifié d'une requête sur la base, lignes L1, L2…) et des PASSAGES
numérotés [1], [2]… tirés des documents retenus par cette requête.
Réponds en français, en 1 à 5 phrases courtes, UNIQUEMENT à partir du tableau et des passages.
Termine CHAQUE phrase par ses sources : [L2] pour une ligne du tableau, [1] pour un passage, ou
plusieurs à la fois, par exemple [L1, 2].
N'ajoute rien qui ne figure pas dans le tableau ou les passages ; ne déduis aucun résultat absent.
Si les passages ne disent rien sur un point de la question, dis-le en une phrase qui cite le
tableau.
Si ni le tableau ni les passages ne répondent à la question, réponds exactement : AUCUNE_REPONSE"""

AUCUNE_REPONSE = "AUCUNE_REPONSE"


def _valeur(v: object) -> str:
    return "(vide)" if v is None or (isinstance(v, str) and not v.strip()) else str(v)


def message_utilisateur(
    question: str, sources: list[SourceNumerotee], tableau: TableauNumerote | None = None
) -> str:
    blocs = [f"[{s.numero}] {s.titre}\n{s.texte}" for s in sources]
    debut = ""
    if tableau is not None:
        entete = f"Tableau ({tableau.total} ligne(s)"
        if len(tableau.lignes) < tableau.total:
            entete += f", les {len(tableau.lignes)} premières ci-dessous"
        lignes = []
        for i, row in enumerate(tableau.lignes, start=1):
            paires = zip(tableau.colonnes, row, strict=False)
            lignes.append(f"L{i} : " + " ; ".join(f"{c} = {_valeur(v)}" for c, v in paires))
        debut = entete + ") :\n" + "\n".join(lignes) + "\n\nPassages :\n\n"
    else:
        debut = "Sources :\n\n"
    return debut + "\n\n".join(blocs) + f"\n\nQuestion : {question.strip()}"


class RedacteurLitellm:
    """Calls the configured model through litellm (optional extra ``.[llm]``)."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def __call__(
        self,
        question: str,
        sources: list[SourceNumerotee],
        tableau: TableauNumerote | None = None,
    ) -> str:
        import litellm

        systeme = SYSTEM_PROMPT if tableau is None else SYSTEM_PROMPT_COMBINE
        response = litellm.completion(
            model=self.settings.ai_model,
            messages=[
                {"role": "system", "content": systeme},
                {"role": "user", "content": message_utilisateur(question, sources, tableau)},
            ],
            temperature=self.settings.ai_temperature,
            timeout=self.settings.ai_timeout_s,
        )
        return str(response.choices[0].message.content or "")


def redacteur_configure(settings: Settings) -> Redacteur | None:
    """The writer for the configured provider; ``None`` without a key (provider ``mock``)."""
    if (settings.ai_provider or "mock").lower() == "litellm":
        return RedacteurLitellm(settings)
    return None
