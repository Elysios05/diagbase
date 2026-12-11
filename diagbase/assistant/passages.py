"""Search in the text of the documents, behind a small interface.

The real search (table ``passages``, full-text index) is delivered by the Données team (#130).
The assistant only depends on :class:`RecherchePassages`; :class:`PassagesEnMemoire` is an
in-memory implementation used by the tests and until the table exists.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Protocol

from sqlalchemy.orm import Session

from diagbase.assistant.texte import extrait, idf, racines


@dataclass(frozen=True)
class FiltresPassages:
    rapport_id: int | None = None


@dataclass
class PassageTrouve:
    """One passage found: where it is (report, page, boxes) and why it matched."""

    passage_id: int
    rapport_id: int
    page: int
    texte: str
    rang: float
    extrait: str
    # ``(debut, fin)`` offsets of the highlighted words in ``extrait``.
    surlignes: list[tuple[int, int]] = field(default_factory=list)
    zones: list[dict[str, Any]] | None = None


class RecherchePassages(Protocol):
    def __call__(
        self, session: Session | None, texte: str, limite: int, filtres: FiltresPassages
    ) -> list[PassageTrouve]: ...


@dataclass
class PassageMemoire:
    passage_id: int
    rapport_id: int
    page: int
    texte: str
    zones: list[dict[str, Any]] | None = None


class PassagesEnMemoire:
    """Word-overlap search over a list of passages (rare words weigh more)."""

    def __init__(self, passages: list[PassageMemoire] | None = None) -> None:
        self.passages = list(passages or [])

    def __call__(
        self, session: Session | None, texte: str, limite: int, filtres: FiltresPassages
    ) -> list[PassageTrouve]:
        cherchees = racines(texte)
        if not cherchees:
            return []
        candidats = [
            p
            for p in self.passages
            if filtres.rapport_id is None or p.rapport_id == filtres.rapport_id
        ]
        poids = idf(racines(p.texte) for p in self.passages)
        found = []
        for p in candidats:
            score = sum(poids.get(r, 0.0) for r in cherchees & racines(p.texte))
            if score > 0:
                court, spans = extrait(p.texte, cherchees)
                found.append(
                    PassageTrouve(
                        p.passage_id, p.rapport_id, p.page, p.texte, score, court, spans, p.zones
                    )
                )
        found.sort(key=lambda f: (-f.rang, f.rapport_id, f.page, f.passage_id))
        return found[:limite]


def recherche_indisponible(
    session: Session | None, texte: str, limite: int, filtres: FiltresPassages
) -> list[PassageTrouve]:
    """Used until the ``passages`` table exists: nothing is found, nothing is invented."""
    return []
