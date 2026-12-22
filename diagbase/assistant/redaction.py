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


class Redacteur(Protocol):
    def __call__(self, question: str, sources: list[SourceNumerotee]) -> str: ...


@dataclass
class Phrase:
    texte: str
    citations: list[int] = field(default_factory=list)


CITATION_RE = re.compile(r"\[(\d+(?:\s*,\s*\d+)*)\]")
SENTENCE_RE = re.compile(r"[^.!?…]+(?:[.!?…]+|$)(?:\s*\[[\d,\s]+\])*")


def phrases_citees(texte: str, nb_sources: int) -> tuple[list[Phrase], int]:
    """Split ``texte`` into sentences and keep those citing an existing source.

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
        for group in CITATION_RE.findall(brut):
            for n in group.split(","):
                v = int(n)
                if 1 <= v <= nb_sources and v not in nums:
                    nums.append(v)
        sans = " ".join(CITATION_RE.sub("", brut).split())
        sans = re.sub(r"\s+([.!?…,;:])", r"\1", sans)
        if nums and re.search(r"\w", sans):
            kept.append(Phrase(sans, nums))
        else:
            removed += 1
    return kept, removed


SYSTEM_PROMPT = """Tu es l'assistant de DiagBase (diagnostics immobiliers, factures, baux, contrôles
techniques).
Réponds en français, en 1 à 4 phrases courtes, UNIQUEMENT à partir des sources numérotées.
Termine CHAQUE phrase par la ou les sources utilisées, au format [1] ou [1, 2].
N'ajoute rien qui ne figure pas dans les sources ; ne déduis aucun résultat absent.
Si les sources ne répondent pas à la question, réponds exactement : AUCUNE_REPONSE"""

AUCUNE_REPONSE = "AUCUNE_REPONSE"


def message_utilisateur(question: str, sources: list[SourceNumerotee]) -> str:
    blocs = [f"[{s.numero}] {s.titre}\n{s.texte}" for s in sources]
    return "Sources :\n\n" + "\n\n".join(blocs) + f"\n\nQuestion : {question.strip()}"


class RedacteurLitellm:
    """Calls the configured model through litellm (optional extra ``.[llm]``)."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def __call__(self, question: str, sources: list[SourceNumerotee]) -> str:
        import litellm

        response = litellm.completion(
            model=self.settings.ai_model,
            messages=[
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": message_utilisateur(question, sources)},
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
