"""Full-text search in the reports (issue #130): cut a document into passages, search them.

A passage is a paragraph or a table row, a few hundred characters at most, with the boxes of its
lines in the PDF. Passages are rebuilt each time a report is extracted (``indexer_rapport``,
called by the pipeline) or on demand (``diagbase passages --reconstruire``).

``rechercher_passages`` is the only search entry point. It gives the same result shape on both
engines; only the ranking differs:
- PostgreSQL: ``websearch_to_tsquery`` with French stemming and accents removed, so
  « combles isolés » finds « isolation des combles »; ranked by ``ts_rank_cd``.
- SQLite (tests, dev): FTS5, accents removed; French roots are approximated by a prefix
  (« isolés » -> ``isol*``) and a few stop words are dropped; ranked by ``bm25``.
"""

from __future__ import annotations

import argparse
import html
import itertools
import logging
import re
import time
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from sqlalchemy import ColumnElement, column, delete, func, literal, literal_column, select, table
from sqlalchemy.dialects.postgresql import REGCONFIG
from sqlalchemy.orm import Session

from diagbase import models as m
from diagbase import vecteurs
from diagbase.config import Settings, get_settings
from diagbase.views import FTS_TABLE, FULLTEXT_CONFIG

log = logging.getLogger(__name__)

MAX_CHARS = 500  # a passage stays short enough to be quoted
LIMITE_MAX = 100
# Highlight markers of the extract (HTML, the rest of the extract is escaped).
MARK_START = "<mark>"
MARK_END = "</mark>"
# Private-use characters used as markers inside SQL, replaced after HTML escaping.
_SQL_START = "\ue000"
_SQL_END = "\ue001"
# PostgreSQL's headline parser drops what looks like an HTML tag (« <flocage> »): the angle
# brackets are hidden behind these characters during ``ts_headline`` and put back after.
_LT = "\ue002"
_GT = "\ue003"

_ROW_GAP = 15.0  # points: a wider gap between two words of a line = table columns
_LINE_DRIFT = 0.7  # a word whose centre is further from the line (x its height) starts a new one
_PAGE_MARK = re.compile(r"^\[page (\d+)\]\s*$")


# --- Cutting a document into passages --------------------------------------------------


@dataclass(frozen=True)
class PassageLu:
    """A passage cut from a document, before it is stored."""

    page: int
    rang: int
    texte: str
    zones: list[dict[str, float]] | None


@dataclass
class _Line:
    texte: str
    top: float
    bottom: float
    x0: float
    x1: float
    is_row: bool


def _lines_of_page(mots: Sequence[Sequence[Any]]) -> list[_Line]:
    """Group the words ``[text, x0, top, x1, bottom]`` of a page into lines.

    The words come in reading order (text layer or OCR). A new line starts when a word goes back
    to the left, or sits clearly above or below the line (a scanned line may drift by a few
    points: tops are not compared to a fixed tolerance but to the height of the words).
    """
    groups: list[list[tuple[str, float, float, float, float]]] = []
    for w in mots:
        word = (str(w[0]), float(w[1]), float(w[2]), float(w[3]), float(w[4]))
        if not word[0].strip():
            continue
        if groups:
            first, last = groups[-1][0], groups[-1][-1]
            height = max(first[4] - first[2], word[4] - word[2], 1.0)
            centre_gap = abs((word[2] + word[4]) / 2 - (first[2] + first[4]) / 2)
            if word[1] >= last[1] and centre_gap <= _LINE_DRIFT * height:
                groups[-1].append(word)
                continue
        groups.append([word])
    lines = []
    for group in groups:
        gaps = [b[1] - a[3] for a, b in itertools.pairwise(group)]
        lines.append(
            _Line(
                texte=" ".join(w[0] for w in group),
                top=min(w[2] for w in group),
                bottom=max(w[4] for w in group),
                x0=min(w[1] for w in group),
                x1=max(w[3] for w in group),
                is_row=any(g > _ROW_GAP for g in gaps),
            )
        )
    return lines


def _split_long(texte: str) -> list[str]:
    """Cut a text longer than ``MAX_CHARS`` on word boundaries."""
    parts: list[str] = []
    current = ""
    for word in texte.split():
        if current and len(current) + 1 + len(word) > MAX_CHARS:
            parts.append(current)
            current = word
        else:
            current = f"{current} {word}" if current else word
    if current:
        parts.append(current)
    return parts


def _passages_from_words(page: dict[str, Any]) -> list[tuple[str, list[_Line]]]:
    """Paragraphs and table rows of a PDF page, with their lines."""
    blocks: list[list[_Line]] = []
    previous: _Line | None = None
    for line in _lines_of_page(page.get("mots") or []):
        new_block = (
            previous is None
            or line.is_row
            or previous.is_row
            # paragraph break: a vertical gap bigger than most of a line height
            or line.top - previous.bottom > 0.8 * max(previous.bottom - previous.top, 1.0)
            or sum(len(x.texte) + 1 for x in blocks[-1]) + len(line.texte) > MAX_CHARS
        )
        if new_block:
            blocks.append([line])
        else:
            blocks[-1].append(line)
        previous = line
    return [(" ".join(x.texte for x in block), block) for block in blocks]


def _text_pages(texte: str) -> dict[int, list[str]]:
    """Lines of each page of the extracted text (pages marked ``[page n]``)."""
    pages: dict[int, list[str]] = {}
    current = 1
    for line in texte.splitlines():
        mark = _PAGE_MARK.match(line.strip())
        if mark:
            current = int(mark.group(1))
            continue
        pages.setdefault(current, []).append(line)
    return pages


def _passages_from_text(lines: list[str]) -> list[str]:
    """Paragraphs (separated by blank lines) and table rows of a text without positions."""
    blocks: list[str] = []
    current: list[str] = []

    def close() -> None:
        if current:
            blocks.append(" ".join(current))
            current.clear()

    for raw in lines:
        line = " ".join(raw.split())
        if not line:
            close()
            continue
        is_row = "\t" in raw or "|" in raw or "   " in raw.strip()
        if is_row:
            close()
            blocks.append(line)
        elif current and sum(len(x) + 1 for x in current) + len(line) > MAX_CHARS:
            close()
            current.append(line)
        else:
            current.append(line)
    close()
    return blocks


def decouper(pages: list[dict[str, Any]] | None, texte: str) -> list[PassageLu]:
    """Cut a document into passages.

    ``pages`` are the words of each PDF page with their boxes (``PdfText.pages``:
    ``{"largeur", "hauteur", "mots": [[text, x0, top, x1, bottom], ...]}``), ``None`` for a Word
    document; ``texte`` is the extracted text, used for a page without words (Word, OCR without
    boxes). Pure function: same input, same passages.
    """
    by_page = _text_pages(texte or "")
    numbers = set(by_page)
    if pages:
        numbers |= set(range(1, len(pages) + 1))
    result: list[PassageLu] = []
    for page_no in sorted(numbers):
        page = pages[page_no - 1] if pages and page_no <= len(pages) else None
        rang = 0
        if page is not None and page.get("mots"):
            largeur = float(page.get("largeur") or 0.0)
            hauteur = float(page.get("hauteur") or 0.0)
            for block_text, block in _passages_from_words(page):
                zones = [
                    {
                        "page": page_no,
                        "x0": round(x.x0, 2),
                        "top": round(x.top, 2),
                        "x1": round(x.x1, 2),
                        "bottom": round(x.bottom, 2),
                        "largeur_page": largeur,
                        "hauteur_page": hauteur,
                    }
                    for x in block
                ]
                for part in _split_long(block_text):
                    rang += 1
                    result.append(PassageLu(page_no, rang, part, zones))
        else:
            for block_text in _passages_from_text(by_page.get(page_no, [])):
                for part in _split_long(block_text):
                    rang += 1
                    result.append(PassageLu(page_no, rang, part, None))
    return result


# --- Storing --------------------------------------------------------------------------


@dataclass(frozen=True)
class Lecture:
    """What was read in a document: words with boxes (None for Word) and text."""

    pages: list[dict[str, Any]] | None
    texte: str


def lire_document(path: Path, settings: Settings) -> Lecture | None:
    """Read a stored document (re-using the extraction's text cache). ``None`` if unreadable;
    never raises, so indexing can never fail an extraction."""
    from diagbase.extraction.service import cached_text  # pipeline-side import, no cycle

    try:
        pdf = cached_text(path, settings)
    except Exception as exc:
        log.warning("passages: document %s unreadable: %s", path, exc)
        return None
    return Lecture(pdf.pages, pdf.texte)


def indexer_rapport(session: Session, rapport_id: int, lecture: Lecture | None) -> int:
    """Replace the passages of a report by those of ``lecture`` (none if ``None``).

    Returns the number of passages. The caller commits.
    """
    session.execute(delete(m.Passage).where(m.Passage.rapport_id == rapport_id))
    if lecture is None:
        return 0
    lus = decouper(lecture.pages, lecture.texte)
    nouveaux = [
        m.Passage(rapport_id=rapport_id, page=p.page, rang=p.rang, texte=p.texte, zones=p.zones)
        for p in lus
    ]
    session.add_all(nouveaux)
    session.flush()
    # Search by meaning (option, issue #134): nothing happens when it is inactive.
    vecteurs.enregistrer_vecteurs(session, nouveaux)
    return len(lus)


def reconstruire_passages(
    session: Session, settings: Settings, rapport_ids: Sequence[int] | None = None
) -> tuple[int, int]:
    """Rebuild the passages of the extracted reports (an existing database, issue #130).

    Returns ``(reports, passages)``. Commits after each report, so a long run can be stopped.
    With the search by meaning active (issue #134), the vector column is added first if it is
    missing, and the vectors are computed again.
    """
    if vecteurs.creer_colonne(session.connection()):
        session.commit()
    query = select(m.Rapport.id, m.Rapport.chemin_stockage).where(m.Rapport.texte_pdf.is_not(None))
    if rapport_ids is not None:
        query = query.where(m.Rapport.id.in_(rapport_ids))
    nb_rapports = nb_passages = 0
    for rapport_id, chemin in session.execute(query.order_by(m.Rapport.id)).all():
        nb_passages += indexer_rapport(session, rapport_id, lire_document(Path(chemin), settings))
        session.commit()
        nb_rapports += 1
    return nb_rapports, nb_passages


# --- Searching ------------------------------------------------------------------------


@dataclass(frozen=True)
class FiltresPassages:
    """Optional restrictions of a search; ``None`` = no restriction."""

    rapport_ids: Sequence[int] | None = None
    # Codes of ``TypeDiagnostic`` (the detected type of the report), e.g. ``["DPE"]``.
    types_diagnostic: Sequence[str] | None = None
    # Only the reports with a diagnostic of this property.
    bien_id: int | None = None


@dataclass(frozen=True)
class PassageTrouve:
    passage_id: int
    rapport_id: int
    fichier_source: str
    type_diagnostic: str | None
    page: int
    rang: int
    texte: str
    zones: list[dict[str, float]] | None
    # Higher = more relevant. Only comparable within one search (the scale depends on the engine).
    pertinence: float
    # Short extract, HTML-escaped, the matching words between ``<mark>`` and ``</mark>``.
    extrait: str


_STOP_WORDS = frozenset(
    {
        "a", "au", "aux", "avec", "ce", "ces", "d", "dans", "de", "des", "du", "en", "est",
        "et", "il", "l", "la", "le", "les", "leur", "ou", "par", "pas", "pour", "qu", "que",
        "qui", "sa", "se", "ses", "son", "sont", "sur", "un", "une", "y",
    }
)  # fmt: skip


def _fts5_query(texte: str) -> str:
    """FTS5 expression for SQLite: every meaningful word, as a rough prefix of its root."""
    terms = []
    for word in re.findall(r"\w+", texte.lower()):
        if word in _STOP_WORDS or (len(word) < 2 and not word.isdigit()):
            continue
        root = word[:-2] if len(word) > 5 else word
        terms.append(f'"{root}"*')
    return " AND ".join(terms)


def _highlight(raw: str) -> str:
    raw = raw.replace(_LT, "<").replace(_GT, ">")
    escaped = html.escape(raw, quote=False)
    return escaped.replace(_SQL_START, MARK_START).replace(_SQL_END, MARK_END)


def _filters(filtres: FiltresPassages | None) -> list[ColumnElement[bool]]:
    if filtres is None:
        return []
    clauses: list[ColumnElement[bool]] = []
    if filtres.rapport_ids is not None:
        clauses.append(m.Passage.rapport_id.in_(list(filtres.rapport_ids)))
    if filtres.types_diagnostic is not None:
        clauses.append(m.Rapport.type_detecte.in_(list(filtres.types_diagnostic)))
    if filtres.bien_id is not None:
        clauses.append(
            m.Passage.rapport_id.in_(
                select(m.Diagnostic.rapport_id).where(m.Diagnostic.bien_id == filtres.bien_id)
            )
        )
    return clauses


def rechercher_passages(
    session: Session,
    texte: str,
    limite: int = 10,
    filtres: FiltresPassages | None = None,
    *,
    role: m.Role,
) -> list[PassageTrouve]:
    """Passages that contain the words of ``texte``, the most relevant first.

    Every word must be found (stop words aside). ``limite`` is kept between 1 and 100. An empty
    question gives an empty list. ``role`` is the role of the person searching, checked here
    (server side): a reader may search every report, as he may already open every document.
    Raises ``PermissionError`` for an unknown role.
    """
    try:
        m.Role(role)
    except ValueError:
        raise PermissionError(f"rôle inconnu : {role!r}") from None
    limite = max(1, min(int(limite), LIMITE_MAX))
    if not texte or not texte.strip():
        return []
    if session.get_bind().dialect.name == "postgresql":
        rows = _search_postgres(session, texte, limite, filtres)
    else:
        rows = _search_sqlite(session, texte, limite, filtres)
    return [
        PassageTrouve(
            passage_id=p.id,
            rapport_id=p.rapport_id,
            fichier_source=fichier,
            type_diagnostic=type_detecte,
            page=p.page,
            rang=p.rang,
            texte=p.texte,
            zones=p.zones,
            pertinence=float(score),
            extrait=_highlight(extrait or ""),
        )
        for p, fichier, type_detecte, score, extrait in rows
    ]


def _search_postgres(
    session: Session, texte: str, limite: int, filtres: FiltresPassages | None
) -> Sequence[Any]:
    config = literal(FULLTEXT_CONFIG, type_=REGCONFIG)
    query = func.websearch_to_tsquery(config, texte)
    recherche: ColumnElement[Any] = literal_column("passages.recherche")
    score = func.ts_rank_cd(recherche, query)
    options = f"StartSel={_SQL_START}, StopSel={_SQL_END}, MaxWords=30, MinWords=12, MaxFragments=0"
    hidden = func.replace(func.replace(m.Passage.texte, "<", _LT), ">", _GT)
    extrait = func.ts_headline(config, hidden, query, options)
    stmt = (
        select(m.Passage, m.Rapport.fichier_source, m.Rapport.type_detecte, score, extrait)
        .join(m.Passage.rapport)
        .where(recherche.bool_op("@@")(query), *_filters(filtres))
        .order_by(score.desc(), m.Passage.id)
        .limit(limite)
    )
    return session.execute(stmt).all()


def _search_sqlite(
    session: Session, texte: str, limite: int, filtres: FiltresPassages | None
) -> Sequence[Any]:
    expression = _fts5_query(texte)
    if not expression:
        return []
    fts = table(FTS_TABLE, column("rowid"))
    fts_name: ColumnElement[Any] = literal_column(FTS_TABLE)
    # bm25: lower = better, hence the minus sign for ``pertinence``.
    score = -func.bm25(fts_name)
    extrait = func.snippet(fts_name, 0, _SQL_START, _SQL_END, " … ", 24)
    stmt = (
        select(m.Passage, m.Rapport.fichier_source, m.Rapport.type_detecte, score, extrait)
        .join(fts, fts.c.rowid == m.Passage.id)
        .join(m.Passage.rapport)
        .where(fts_name.bool_op("MATCH")(expression), *_filters(filtres))
        .order_by(func.bm25(fts_name), m.Passage.id)
        .limit(limite)
    )
    return session.execute(stmt).all()


# --- Command line -----------------------------------------------------------------------


def run_cli(args: argparse.Namespace) -> int:
    """``diagbase passages [--reconstruire] [--chercher TEXTE]``."""
    from diagbase.db import session_factory

    settings = get_settings()
    with session_factory()() as session:
        if args.reconstruire:
            debut = time.perf_counter()
            rapports, passages = reconstruire_passages(session, settings)
            duree = time.perf_counter() - debut
            print(f"{passages} passages reconstruits pour {rapports} rapports en {duree:.1f} s")
        if args.chercher:
            debut = time.perf_counter()
            trouves = rechercher_passages(session, args.chercher, 10, role=m.Role.ADMIN)
            duree_ms = (time.perf_counter() - debut) * 1000
            for t in trouves:
                print(f"rapport {t.rapport_id} p. {t.page} ({t.pertinence:.3f}) : {t.extrait}")
            print(f"{len(trouves)} passage(s) en {duree_ms:.1f} ms")
        if not args.reconstruire and not args.chercher:
            total = session.scalar(select(func.count()).select_from(m.Passage)) or 0
            print(f"{total} passages en base (--reconstruire pour les recalculer)")
    return 0
