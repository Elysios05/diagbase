"""Small French text helpers shared by the assistant (no dependency, no network).

Words are compared on a *light stem*: lower case, no accents, a few common endings removed
(``isolés`` and ``isolation`` both give ``isol``). It is crude on purpose: easy to explain,
identical on both sides of a comparison.
"""

from __future__ import annotations

import math
import re
from collections.abc import Iterable
from dataclasses import dataclass

from diagbase.nlsql.moteur import fold

WORD_RE = re.compile(r"[a-z0-9]+")

# Words that carry no meaning for a search (folded, accent-free).
_STOPWORDS = """
    a au aux avec ce ces cet cette c d de des du dans elle elles en est et etre il ils je j
    l la le les leur leurs lui m ma mais me mes moi mon n ne nos notre nous on ou par pas
    pour qu que qui quoi s sa se ses si son sont sur t ta te tes toi ton tu un une vos votre
    vous y quel quelle quels quelles quand comment ou dont lequel laquelle lesquels est-ce
    ceci cela ca tout tous toute toutes plus moins tres bien faut peut peux puis puisse
    fait faire fais dois doit veux voudrais aimerais savoir sais dire dit disent indique
    mentionne precise ecrit concernant propos sujet ete avoir ai as avez ont etait selon
apres
"""
STOPWORDS = frozenset(_STOPWORDS.split())

ENDINGS = (
    "issements",
    "issement",
    "ements",
    "ement",
    "ations",
    "ation",
    "itions",
    "ition",
    "euses",
    "euse",
    "eurs",
    "eur",
    "ees",
    "ee",
    "es",
    "er",
    "ez",
    "e",
    "s",
    "x",
)


def stem(word: str) -> str:
    """Light stem of an already folded word (keeps at least 3 letters)."""
    for ending in ENDINGS:
        if word.endswith(ending) and len(word) - len(ending) >= 3:
            return word[: -len(ending)]
    return word


@dataclass(frozen=True)
class Mot:
    """A word of a text: its stem and its position in the original text."""

    racine: str
    debut: int
    fin: int


def mots(texte: str) -> list[Mot]:
    """Meaningful words of ``texte`` with their offsets (``fold`` keeps offsets)."""
    out = []
    for m in WORD_RE.finditer(fold(texte)):
        word = m.group()
        if word in STOPWORDS or (len(word) < 2 and not word.isdigit()):
            continue
        out.append(Mot(stem(word), m.start(), m.end()))
    return out


def racines(texte: str) -> set[str]:
    return {m.racine for m in mots(texte)}


def idf(documents: Iterable[set[str]]) -> dict[str, float]:
    """Inverse document frequency of every stem: rare words weigh more."""
    docs = list(documents)
    counts: dict[str, int] = {}
    for doc in docs:
        for r in doc:
            counts[r] = counts.get(r, 0) + 1
    n = len(docs)
    return {r: math.log(1 + n / c) for r, c in counts.items()}


def surlignes(texte: str, cherchees: set[str]) -> list[tuple[int, int]]:
    """Offsets ``(debut, fin)`` in ``texte`` of the words whose stem is searched."""
    return [(m.debut, m.fin) for m in mots(texte) if m.racine in cherchees]


EXTRAIT_MAX = 320


def extrait(
    texte: str, cherchees: set[str], longueur: int = EXTRAIT_MAX
) -> tuple[str, list[tuple[int, int]]]:
    """Cut ``texte`` around its first searched word; return the excerpt and its highlights.

    The highlights are ``(debut, fin)`` offsets *in the excerpt*, so the screen can wrap
    them in a ``<mark>`` without interpreting any HTML.
    """
    texte = " ".join(texte.split())
    spans = surlignes(texte, cherchees)
    if len(texte) <= longueur:
        return texte, spans
    start = max(0, (spans[0][0] if spans else 0) - longueur // 4)
    if start:
        space = texte.find(" ", start)
        start = space + 1 if 0 <= space < start + 30 else start
    end = min(len(texte), start + longueur)
    if end < len(texte):
        space = texte.rfind(" ", start, end)
        end = space if space > start + longueur // 2 else end
    prefix = "… " if start else ""
    suffix = " …" if end < len(texte) else ""
    shift = len(prefix) - start
    kept = [(d + shift, f + shift) for d, f in spans if d >= start and f <= end]
    return prefix + texte[start:end] + suffix, kept


# --- Search terms of a question ----------------------------------------------------------

RAPPORT_RE = re.compile(
    r"\b(?:rapports?|documents?|dossiers?|pdf)\s+(?:n\s*[°o.]?\s*|numero\s+|no\s+|#\s*)?(\d+)\b"
)

# Words that say *where* to look rather than *what*: not searched.
META = racines(
    "rapport rapports document documents dossier pdf passage passages extrait extraits "
    "citation observations guide outil diagbase utiliser parle question"
)


def sans_reference(question: str) -> str:
    """The question without the report reference, for the text search."""
    return RAPPORT_RE.sub(" ", fold(question))


def termes_recherche(question: str) -> str:
    """The words worth searching (report reference and « where to look » words removed)."""
    texte = sans_reference(question)
    kept = [w for w in WORD_RE.findall(texte) if racines(w) and not racines(w) <= META]
    return " ".join(kept)
