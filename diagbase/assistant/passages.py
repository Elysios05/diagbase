"""Search in the text of the documents, behind a small interface.

The real search (table ``passages``, full-text index, #130) is adapted by
:class:`RecherchePassagesBase`. The assistant only depends on :class:`RecherchePassages`;
:class:`PassagesEnMemoire` is an in-memory implementation used by the unit tests.
"""

from __future__ import annotations

import html
import re
from dataclasses import dataclass, field
from itertools import combinations
from typing import Any, Protocol

from sqlalchemy.orm import Session

from diagbase import passages as base
from diagbase import vecteurs
from diagbase.assistant.texte import extrait, idf, racines
from diagbase.models import Role


@dataclass(frozen=True)
class FiltresPassages:
    rapport_id: int | None = None
    # Combined answer (#220): only the documents kept by the SQL filter.
    rapport_ids: tuple[int, ...] | None = None

    def ids(self) -> list[int] | None:
        """The documents searched; ``None`` = all of them."""
        if self.rapport_id is not None:
            return [self.rapport_id]
        return None if self.rapport_ids is None else list(self.rapport_ids)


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
        ids = filtres.ids()
        candidats = [p for p in self.passages if ids is None or p.rapport_id in ids]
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


# --- Real search (table ``passages``, #130) ------------------------------------------------

MARK_RE = re.compile(r"<mark>(.*?)</mark>", re.S)
# The full-text search requires every word: with fewer results, retry with fewer words, but
# keep at least half of them (a passage sharing a single word of five is not an answer).
MAX_TERMES = 6


def marques_vers_positions(extrait_html: str) -> tuple[str, list[tuple[int, int]]]:
    """``a <mark>b</mark> &amp; c`` → (``a b & c``, [(2, 3)]): plain text and offsets."""
    texte: list[str] = []
    spans: list[tuple[int, int]] = []
    pos = 0
    longueur = 0
    for m in MARK_RE.finditer(extrait_html):
        avant = html.unescape(extrait_html[pos : m.start()])
        mot = html.unescape(m.group(1))
        texte += [avant, mot]
        longueur += len(avant)
        spans.append((longueur, longueur + len(mot)))
        longueur += len(mot)
        pos = m.end()
    texte.append(html.unescape(extrait_html[pos:]))
    return "".join(texte), spans


class RecherchePassagesBase:
    """Adapter to :func:`diagbase.passages.rechercher_passages` for one role."""

    def __init__(self, role: Role) -> None:
        self.role = role

    def _chercher(
        self, session: Session, texte: str, limite: int, filtres: FiltresPassages
    ) -> list[base.PassageTrouve]:
        return base.rechercher_passages(
            session, texte, limite, base.FiltresPassages(rapport_ids=filtres.ids()), role=self.role
        )

    def __call__(
        self, session: Session | None, texte: str, limite: int, filtres: FiltresPassages
    ) -> list[PassageTrouve]:
        if session is None:
            return []
        termes = list(dict.fromkeys(texte.split()))[:MAX_TERMES]
        found: dict[int, base.PassageTrouve] = {}
        for k in range(len(termes), (len(termes) + 1) // 2 - 1, -1):
            for combinaison in combinations(termes, k):
                for p in self._chercher(session, " ".join(combinaison), limite, filtres):
                    if p.passage_id not in found or p.pertinence > found[p.passage_id].pertinence:
                        found[p.passage_id] = p
            if found:  # the most words matched wins; fewer words only when nothing was found
                break
        best = sorted(found.values(), key=lambda p: (-p.pertinence, p.passage_id))[:limite]
        # Search by meaning, optional (issue #134, Données): fused with the full-text ranking
        # when active; otherwise ``best`` comes back unchanged.
        best = vecteurs.completer_par_le_sens(
            session, texte, best, limite, base.FiltresPassages(rapport_ids=filtres.ids()),
            role=self.role,
        )  # fmt: skip
        out = []
        for p in best:
            court, spans = marques_vers_positions(p.extrait)
            out.append(
                PassageTrouve(
                    p.passage_id,
                    p.rapport_id,
                    p.page,
                    p.texte,
                    p.pertinence,
                    court,
                    spans,
                    [dict(z) for z in p.zones] if p.zones else None,
                )
            )
        return out
