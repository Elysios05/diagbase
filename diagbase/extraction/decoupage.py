"""Split a PDF holding several diagnostics (dossier de diagnostic technique) into segments.

Each page is classified on its own text (``detection``), then consecutive pages are grouped:

* a page whose top lines carry one report title (« État de l'installation intérieure
  d'électricité ») is a *titled* page of that type;
* a cover page (« Dossier de diagnostic technique ») or a table of contents (« Sommaire », or
  the titles of several types) creates no segment;
* a page without a title but whose text clearly names one type (a title further down, as on a
  noisy scan) is *typed*;
* any other page (blank, annex, weak mention) is *undecided*.

A titled or typed page of a type other than the current segment's opens a new segment; a page
of the same type continues it. An undecided page joins the segment before it (pages before the
first segment join the first one, so no diagnostic page is ever dropped). A document where no
type is found gives one segment of unknown type over all its pages: a single-diagnostic PDF
always gives exactly one segment.

``domaine`` (a domain code chosen at deposit) limits the detection to that domain's types;
``None`` (the default) looks at every domain.

Pure functions: no database, no network. Pages are numbered from 1, bounds included.
"""

from __future__ import annotations

import io
import logging
import re
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import TYPE_CHECKING

from PIL import Image

from diagbase.extraction.detection import (
    TITLE_WEIGHT,
    code_scores,
    detect_code,
    title_codes,
    type_member,
)
from diagbase.extraction.pdftext import (
    MIN_CHARS_PER_PAGE,
    PdfText,
    deskew,
    extract_text,
    ocr_available,
    ocr_head,
    parallel_reads,
    render_page_heads,
)
from diagbase.normalisation import strip_accents
from diagbase.pdfium_verrou import PDFIUM

if TYPE_CHECKING:
    from diagbase.domaines.immobilier.types import TypeDiagnostic

log = logging.getLogger(__name__)

# Top part of a scanned page read to split a bundle: the 4 head lines of every demo layout end
# above 21 % of the page height (cover page included); the margin covers a skewed scan.
HEAD_FRACTION = 0.3

# The title of a report sits in its first lines (after the firm's header line).
HEAD_LINES = 4
_PAGE_MARK = re.compile(r"^\[page (\d+)\]\n", re.MULTILINE)
_COVER = re.compile(r"dossier\s+de\s+diagnostics?\s+techniques?|\bddt\b")
_CONTENTS = re.compile(r"\bsommaire\b|table\s+des\s+matieres")


@dataclass
class Segment:
    # The pipeline and the tests read ``.value``: the enumeration member (detection.type_member).
    # None for a type of another domain than real estate: ``code`` holds it.
    type: TypeDiagnostic | None
    page_debut: int
    page_fin: int
    raisons: list[str] = field(default_factory=list)
    code: str | None = None  # type code, any domain


def _member(code: str | None) -> TypeDiagnostic | None:
    """The real estate member of ``code``, None for no type or a type of another domain."""
    if code is None:
        return None
    try:
        return type_member(code)
    except ValueError:
        return None


class _Kind(Enum):
    TITLED = "titled"
    TYPED = "typed"
    SKIPPED = "skipped"  # cover page or table of contents
    UNDECIDED = "undecided"


@dataclass
class _Page:
    kind: _Kind
    type: str | None  # type code
    raison: str


def pages_du_texte(document: PdfText) -> list[str]:
    """Text of each page, from the ``[page N]`` marks written by ``extract_text``.

    A text without marks (a Word document) is one page."""
    texte = document.texte
    marks = list(_PAGE_MARK.finditer(texte))
    if not marks:
        return [texte]
    pages: list[str] = []
    for i, mark in enumerate(marks):
        end = marks[i + 1].start() if i + 1 < len(marks) else len(texte)
        pages.append(texte[mark.end() : end].strip("\n"))
    return pages


def _head(page: str) -> str:
    # One line: a long title is often cut in two (« ... CONTENANT DE » / « L'AMIANTE »).
    lines = [line for line in page.splitlines() if line.strip()]
    return " ".join(lines[:HEAD_LINES])


def _classify(page: str, domaine: str | None = None) -> _Page:
    if not page.strip():
        return _Page(_Kind.UNDECIDED, None, "page sans texte")
    head = _head(page)
    head_titles = title_codes(head, domaine)
    page_titles = title_codes(" ".join(page.splitlines()), domaine)
    folded_head = strip_accents(head).lower()
    contents = _CONTENTS.search(folded_head) is not None
    cover = _COVER.search(folded_head) is not None
    # A cover page or a contents page lists the reports: its head may show one of the titles.
    if len(head_titles) == 1 and not ((contents or cover) and len(page_titles) > 1):
        code = next(iter(head_titles))
        return _Page(_Kind.TITLED, code, f"intitulé « {code} » en haut de page")
    if contents:
        return _Page(_Kind.SKIPPED, None, "sommaire")
    if cover:
        return _Page(_Kind.SKIPPED, None, "page de garde")
    if len(head_titles) > 1 or len(page_titles) > 1:
        return _Page(_Kind.SKIPPED, None, "intitulés de plusieurs types (sommaire)")
    found = detect_code(page, domaine)
    if found is not None and code_scores(page, domaine)[found] >= TITLE_WEIGHT:
        return _Page(_Kind.TYPED, found, f"texte de type « {found} »")
    if found is not None:
        return _Page(_Kind.UNDECIDED, None, f"simple mention du type « {found} »")
    return _Page(_Kind.UNDECIDED, None, "aucun type reconnu")


def decouper_pages(pages: list[str], domaine: str | None = None) -> list[Segment]:
    """Segments of a document given the text of each page (see the module docstring)."""
    segments: list[Segment] = []
    pending: list[str] = []  # reasons of undecided pages met before the first segment
    for number, page in enumerate(pages, start=1):
        info = _classify(page, domaine)
        current = segments[-1] if segments else None
        if info.kind is _Kind.SKIPPED:
            if current is None:
                # Never opens nor stretches a segment; dropped if before the first one.
                continue
            # Inside the liasse (a second contents page...): kept with the segment before, so
            # that every page after the first diagnostic belongs to one segment.
            current.page_fin = number
            current.raisons.append(f"page {number} : {info.raison}, rattachée")
            continue
        if info.kind is _Kind.UNDECIDED:
            if current is None:
                pending.append(f"page {number} : {info.raison}, rattachée au segment suivant")
            else:
                current.page_fin = number
                current.raisons.append(f"page {number} : {info.raison}, rattachée")
            continue
        if current is not None and current.type == info.type:
            current.page_fin = number
            current.raisons.append(f"page {number} : {info.raison}")
            continue
        start = number - len(pending)
        segments.append(Segment(_member(info.type), start, number, [*pending], code=info.type))
        segments[-1].raisons.append(f"page {number} : {info.raison}")
        pending = []
    if not segments:
        return [Segment(None, 1, max(len(pages), 1), ["aucun type de diagnostic reconnu"])]
    return segments


def decouper(document: PdfText, domaine: str | None = None) -> list[Segment]:
    """Segments of a document read by ``extract_text`` (scanned pages: their OCR text)."""
    return decouper_pages(pages_du_texte(document), domaine)


@dataclass
class LectureDecoupage:
    """What the deposit reads of a PDF to split it (see :func:`lire_pour_decoupage`)."""

    pages: list[str]  # text of each page: text layer, or the OCR of the top of a scanned page
    nb_pages: int
    pages_ocr: int = 0  # scanned pages whose top was read by OCR
    duree_ocr: float = 0.0  # seconds spent on that OCR (wall clock)
    alertes: list[str] = field(default_factory=list)


def lire_pour_decoupage(path: Path, ocr: bool = True, lang: str = "fra") -> LectureDecoupage:
    """Text of each page of a PDF, enough to split it, without the full OCR of the extraction.

    Pages with a text layer are read as by ``extract_text``. A page without one (scanned) is
    read by OCR on its top only (:data:`HEAD_FRACTION`, where report titles sit), straightened
    first when it is askew (:func:`~diagbase.extraction.pdftext.deskew`), the pages side by side
    when several CPUs are available. Without tesseract, or with ``ocr=False``,
    scanned pages stay empty: the PDF then goes through as one report, as before."""
    document = extract_text(path, ocr_enabled=False)
    pages = pages_du_texte(document) if document.nb_pages else []
    lecture = LectureDecoupage(pages, document.nb_pages, alertes=list(document.alertes))
    scanned = [i for i, text in enumerate(pages) if len(text.strip()) < MIN_CHARS_PER_PAGE]
    if not scanned or not ocr or not ocr_available():
        return lecture
    start = time.perf_counter()
    try:
        images = render_page_heads(path, scanned, HEAD_FRACTION)
    except Exception as exc:  # unreadable pages: split on the text layer alone, as before
        log.warning("cannot render the scanned pages of %s: %s", path, exc)
        lecture.alertes.append(f"pages scannées illisibles : {exc}")
        return lecture

    def read(image: Image.Image) -> str:
        try:
            # A page scanned askew (more than DESKEW_MIN_DEG) is straightened first, as for
            # the full reading (#123): its title then reads as one line (#126).
            straight, _angle = deskew(image)
            return ocr_head(straight, lang)
        except Exception as exc:  # one unreadable page must not block the deposit
            log.warning("OCR of a page head failed for %s: %s", path, exc)
            return ""

    # Tesseract runs in its own processes: the pages are read side by side.
    with ThreadPoolExecutor(max_workers=parallel_reads()) as pool:
        for index, text in zip(scanned, pool.map(read, images), strict=True):
            pages[index] = text
            if not text.strip():
                lecture.alertes.append(f"haut de la page {index + 1} illisible par OCR")
    lecture.pages_ocr = len(scanned)
    lecture.duree_ocr = time.perf_counter() - start
    return lecture


def extraire_pages(pdf_bytes: bytes, debut: int, fin: int) -> bytes:
    """A new PDF made of pages ``debut`` to ``fin`` (from 1, bounds included) of ``pdf_bytes``."""
    import pypdfium2 as pdfium

    with PDFIUM:
        source = pdfium.PdfDocument(pdf_bytes)
        try:
            total = len(source)
            if not 1 <= debut <= fin <= total:
                raise ValueError(f"pages {debut} à {fin} hors du document ({total} pages)")
            target = pdfium.PdfDocument.new()
            try:
                target.import_pages(source, list(range(debut - 1, fin)))
                out = io.BytesIO()
                target.save(out)
                return out.getvalue()
            finally:
                target.close()
        finally:
            source.close()
