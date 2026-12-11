"""The user guide cut into sections (one per ``##`` or ``###`` heading).

The cut depends only on the Markdown headings, not on the wording of the guide: it keeps working
while the guide is rewritten. Headings inside code blocks are ignored.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

from diagbase.assistant.texte import idf, mots, racines

GUIDE_PATH = Path(__file__).resolve().parents[2] / "docs" / "guide-utilisateur.md"
# Where the screen shows the guide; the anchor of a section is appended after ``#``.
GUIDE_URL = "/aide"

HEADING_RE = re.compile(r"^(#{1,6})\s+(.+?)\s*#*\s*$")
FENCE_RE = re.compile(r"^\s*(```|~~~)")
IMAGE_RE = re.compile(r"!\[[^\]]*\]\([^)]*\)")
LINK_RE = re.compile(r"\[([^\]]+)\]\([^)]*\)")
MARKUP_RE = re.compile(r"[*_`]+")


@dataclass
class Section:
    titre: str
    ancre: str
    niveau: int
    # Titles from the ``##`` parent down to this section, e.g. ["Réviser", "Décider une cause"].
    chemin: list[str]
    texte: str
    paragraphes: list[str] = field(default_factory=list)

    @property
    def lien(self) -> str:
        return f"{GUIDE_URL}#{self.ancre}"


def ancre(titre: str) -> str:
    """GitHub-style anchor: lower case, punctuation removed, spaces become hyphens."""
    out = re.sub(r"[^\w\- ]", "", titre.strip().lower())
    return out.replace(" ", "-")


def _nettoyer(ligne: str) -> str:
    ligne = IMAGE_RE.sub("", ligne)
    ligne = LINK_RE.sub(r"\1", ligne)
    return MARKUP_RE.sub("", ligne).strip()


def _paragraphes(lignes: list[str]) -> list[str]:
    """Paragraphs, list items and table rows, as plain text."""
    out: list[str] = []
    courant: list[str] = []

    def fermer() -> None:
        if courant:
            out.append(" ".join(courant))
            courant.clear()

    for brut in lignes:
        ligne = brut.strip()
        if not ligne or FENCE_RE.match(ligne):
            fermer()
            continue
        if re.fullmatch(r"\|?[\s:|-]+\|?", ligne):  # table separator
            continue
        if ligne.startswith("|"):
            fermer()
            cellules = [_nettoyer(c) for c in ligne.strip("|").split("|")]
            out.append(" : ".join(c for c in cellules if c))
            continue
        if re.match(r"^([-*+]|\d+[.)])\s+", ligne):
            fermer()
            ligne = re.sub(r"^([-*+]|\d+[.)])\s+", "", ligne)
        texte = _nettoyer(ligne)
        if texte:
            courant.append(texte)
    fermer()
    return [p for p in out if p]


def decouper_guide(markdown: str) -> list[Section]:
    """One section per ``##`` / ``###`` heading; its text runs until the next such heading."""
    sections: list[Section] = []
    vues: dict[str, int] = {}
    parent = ""
    titre: str | None = None
    niveau = 0
    lignes: list[str] = []
    in_code = False

    def fermer() -> None:
        if titre is None:
            return
        base = ancre(titre)
        n = vues.get(base, 0)
        vues[base] = n + 1
        paras = _paragraphes(lignes)
        chemin = [titre] if niveau == 2 or not parent else [parent, titre]
        sections.append(
            Section(
                titre=titre,
                ancre=base if n == 0 else f"{base}-{n}",
                niveau=niveau,
                chemin=chemin,
                texte="\n".join(paras),
                paragraphes=paras,
            )
        )

    for ligne in markdown.splitlines():
        if FENCE_RE.match(ligne):
            in_code = not in_code
        m = None if in_code else HEADING_RE.match(ligne)
        if m and len(m.group(1)) in (2, 3):
            fermer()
            titre, niveau, lignes = _nettoyer(m.group(2)), len(m.group(1)), []
            if niveau == 2:
                parent = titre
        elif m and len(m.group(1)) == 1:
            continue  # document title
        else:
            lignes.append(ligne)
    fermer()
    return sections


_cache: dict[Path, tuple[float, list[Section]]] = {}


def charger_guide(path: Path = GUIDE_PATH) -> list[Section]:
    """Sections of the guide file, re-read when the file changes; [] if it is missing."""
    try:
        mtime = path.stat().st_mtime
    except OSError:
        return []
    cached = _cache.get(path)
    if cached and cached[0] == mtime:
        return cached[1]
    sections = decouper_guide(path.read_text(encoding="utf-8"))
    _cache[path] = (mtime, sections)
    return sections


@dataclass
class SectionTrouvee:
    section: Section
    score: float
    # Best paragraph of the section for the question.
    paragraphe: str


TITLE_WEIGHT = 3.0


def chercher_sections(
    sections: list[Section], question: str, limite: int = 3
) -> list[SectionTrouvee]:
    """Sections sharing words with the question, best first (title words weigh triple)."""
    cherchees = racines(question)
    if not cherchees or not sections:
        return []
    poids = idf(racines(s.titre + "\n" + s.texte) for s in sections)
    found: list[SectionTrouvee] = []
    for s in sections:
        titre = racines(" ".join(s.chemin))
        corps = racines(s.texte)
        score = sum(poids.get(r, 0.0) * TITLE_WEIGHT for r in cherchees & titre)
        score += sum(poids.get(r, 0.0) for r in cherchees & corps)
        if score <= 0:
            continue
        best = max(
            s.paragraphes or [s.titre],
            key=lambda p: sum(poids.get(m.racine, 0.0) for m in mots(p) if m.racine in cherchees),
        )
        found.append(SectionTrouvee(s, score, best))
    found.sort(key=lambda f: -f.score)
    return found[:limite]
