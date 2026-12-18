"""Where each extracted value is written in the document (issue #103).

For each non-null value of an extraction output (and its ``extrait_justificatif``), find the
words that carry it on the PDF page, so that the review screen can frame them. The words
come from :attr:`diagbase.extraction.pdftext.PdfText.pages`: pdfplumber words for a text
page, the tesseract words the OCR text was built from for a scanned page (already in PDF
points).

The comparison is tolerant to what does not change a value (case, accents, spaces, line
breaks, punctuation between words, decimal comma or point, ``19/09/2017`` for
``2017-09-19``), but nothing is ever guessed: a value that is not found has no zone.

Several occurrences: the one closest to the field's context is kept (its label, such as
« Classe énergie », or for a row of a list the row's code or material), otherwise all of
them. Values that are too ambiguous on their own are only placed next to their context:
short values (one or two characters, « D », « 2 ») and controlled vocabularies, whose
written form differs from the stored one (``ABSENCE`` written « Non », ``PRESENCE`` written
« Exposé », ``APPARTEMENT`` written « App. »). Without context found, they get no zone.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, TypedDict

from diagbase.extraction.lecture_mock import MOIS


class Zone(TypedDict):
    """A framed area of a page, as stored in ``Rapport.positions`` (issue #102): PDF points,
    origin top left, pages numbered from 1."""

    page: int
    x0: float
    top: float
    x1: float
    bottom: float
    largeur_page: float
    hauteur_page: float


# Output keys that are not values read in the document.
SKIPPED_KEYS = {"type_diagnostic", "alertes", "niveau_confiance"}


@dataclass(frozen=True)
class _Tables:
    """What localisation reads from the domain of the document (``ExtractionSpec``, lists)."""

    reading_labels: Mapping[str, list[str]]  # key -> labels (the mock reader's LABELS)
    field_labels: Mapping[str, str]  # output field -> key of reading_labels
    written_forms: Mapping[str, list[str]]  # controlled value -> ways it is written
    list_keys: Mapping[str, str]  # identifying field of a row of each list: its context


def _tables(extraction: dict[str, Any]) -> _Tables:
    """Tables of the domain of the extraction's type; of every domain (the first one wins
    on a clash) when the type is missing or unknown."""
    from diagbase.domaines import DOMAINES, domain_of_type

    code = extraction.get("type_diagnostic")
    try:
        domains = [domain_of_type(str(code))]
    except KeyError:
        domains = list(DOMAINES.values())
    first_wins = list(reversed(domains))
    return _Tables(
        reading_labels={k: v for d in first_wins for k, v in d.extraction.reading_labels.items()},
        field_labels={k: v for d in first_wins for k, v in d.extraction.field_labels.items()},
        written_forms={k: v for d in first_wins for k, v in d.extraction.written_forms.items()},
        list_keys={k: s.key for d in first_wins for k, s in d.lists.items()},
    )


# Names of the real estate domain kept here until P1-10 (``FIELD_LABELS`` and ``VOCABULARY``
# moved to ``domaines/immobilier/extraction.py``), looked up on first access so that loading
# this module never loads the registry.
if TYPE_CHECKING:
    LIST_KEYS: dict[str, str]
    FIELD_LABELS: dict[str, str]
    VOCABULARY: dict[str, list[str]]
else:

    def __getattr__(name: str) -> Any:
        from diagbase.domaines.immobilier import extraction
        from diagbase.domaines.immobilier.types import LISTS

        if name == "LIST_KEYS":
            return {list_name: spec.key for list_name, spec in LISTS.items()}
        if name in ("FIELD_LABELS", "VOCABULARY"):
            return getattr(extraction, name)
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


# Labels of narrative reports, beside those of the heuristic's table.
EXTRA_LABELS: dict[str, list[str]] = {
    "date_visite": ["La visite a eu lieu le"],
    "date_rapport": ["Rapport rédigé le"],
    "presence_amiante": ["Conclusion"],
    "presence_plomb": ["Conclusion", "Concl."],
    "presence_termites": ["Conclusion", "Concl."],
}
# Sentences of narrative reports from which the extraction reads a verdict (same sentences
# as the heuristic extractor): the sentence is the source of the coded value.
PHRASES: dict[tuple[str, str], list[str]] = {
    ("presence_amiante", "ABSENCE"): ["il n'a pas été repéré"],
    ("presence_amiante", "PRESENCE"): ["il a été repéré"],
    ("presence_termites", "ABSENCE"): ["il n'a pas été repéré"],
    ("presence_termites", "PRESENCE"): ["il a été repéré"],
    ("presence_plomb", "ABSENCE"): ["Aucun revêtement ne présente de concentration au-delà"],
    ("presence_plomb", "PRESENCE"): ["Des revêtements contenant du plomb au-delà"],
}
# Values whose word, found once in the whole document, can only be this value (« un
# appartement » in a narrative report). Never a verdict: « présence » once may be the title
# (« État relatif à la présence de termites »), « conforme » once the legend of a grid.
SELF_EVIDENT = {"appartement", "maison", "immeuble", "local commercial"}
VOCABULARY_FIELDS = {
    "type_bien",
    "presence_amiante",
    "presence_plomb",
    "presence_termites",
    "resultat",
    "exposition",
}
# A positive verdict word preceded by a negation is the negative verdict (« Non exposé »).
NEGATED = r"(?<!non )(?<!pas )"
SHORT = 2  # values of at most this many letters/digits are placed next to their context only
# Off the context's line, the nearest line below wins; the horizontal gap only breaks ties.
VERTICAL_WEIGHT = 10.0
HORIZONTAL_WEIGHT = 0.25
LEFT_PENALTY = 200.0  # on the same line, a value left of its label is a last resort
MAX_CONTEXT_DISTANCE = 600.0  # about a page width: further, the context is not this value's
ROW_GAP = 0.5  # points: boxes this close vertically sit on the same line

ALNUM = r"[^\W_]"
SEP = r"[\W_]*"


# --- Text of a page ------------------------------------------------------------------------


def _fold_char(c: str, lower: bool) -> str:
    """One character without its accent (``é`` -> ``e``, ``²`` -> ``2``), same length."""
    base = unicodedata.normalize("NFKD", c)[:1] or c
    if lower:
        base = base.lower()
    return base if len(base) == 1 else c


def fold(text: str, lower: bool = True) -> str:
    return "".join(_fold_char(c, lower) for c in text)


# « m² » / « cm² » as tesseract reads them (« m? », « m° », « m* »): the same reading as
# the heuristic's ``clean_ocr``, kept one character for one so that boxes stay aligned.
OCR_SQUARE = re.compile(r"(?<![^\W_])(c?m)[?°*](?!\d)")
# « Cl. » (classe) read with a capital I, as the heuristic reads it back.
OCR_CLASS = re.compile(r"(?<![^\W_])CI\.")
# Letter + digits codes (« R01 », « E05 ») as tesseract may read them (« ROI », « EO5 »):
# the heuristic reads them back the same way (``normalize_code``).
OCR_DIGITS = {"0": "[0o]", "1": "[1il]", "5": "[5s]"}


def _ocr_units(text: str) -> str:
    text = OCR_SQUARE.sub(lambda m: m.group(1) + "2", text)
    return OCR_CLASS.sub("Cl.", text)


@dataclass
class _Box:
    page: int
    x0: float
    top: float
    x1: float
    bottom: float


@dataclass
class _Page:
    number: int
    width: float
    height: float
    words: list[list[Any]]  # [text, x0, top, x1, bottom]
    text: str  # folded, lower case
    text_case: str  # folded, case kept
    owner: list[int]  # word index of each character, -1 for the spaces between words
    starts: list[int]  # first character of each word
    ocr: bool  # read by tesseract: OCR look-alikes are accepted (codes, « m? » for « m² »)

    @classmethod
    def build(cls, number: int, page: dict[str, Any]) -> _Page:
        parts: list[str] = []
        owner: list[int] = []
        starts: list[int] = []
        pos = 0
        for i, word in enumerate(page["mots"]):
            if parts:
                parts.append(" ")
                owner.append(-1)
                pos += 1
            text = str(word[0])
            starts.append(pos)
            parts.append(text)
            owner.extend([i] * len(text))
            pos += len(text)
        ocr = bool(page.get("ocr"))
        raw = "".join(parts)
        if ocr:
            raw = _ocr_units(raw)
        return cls(
            number,
            float(page["largeur"]),
            float(page["hauteur"]),
            page["mots"],
            fold(raw),
            fold(raw, lower=False),
            owner,
            starts,
            ocr,
        )

    def boxes(self, start: int, end: int) -> list[_Box]:
        """Boxes of the characters ``[start, end)``, one per line. A word only partly in the
        match is cut in proportion of its characters (« Chambre 2 » glued to « Conduit »)."""
        lines: list[_Box] = []
        for i in sorted({self.owner[k] for k in range(start, end) if self.owner[k] >= 0}):
            text, x0, top, x1, bottom = self.words[i]
            first = self.starts[i]
            n = max(len(str(text)), 1)
            a = max(start - first, 0) / n
            b = min(end - first, n) / n
            box = _Box(self.number, x0 + (x1 - x0) * a, top, x0 + (x1 - x0) * b, bottom)
            line = lines[-1] if lines else None
            if line and box.top < line.bottom - ROW_GAP and line.top < box.bottom - ROW_GAP:
                line.x0, line.x1 = min(line.x0, box.x0), max(line.x1, box.x1)
                line.top, line.bottom = min(line.top, box.top), max(line.bottom, box.bottom)
            else:
                lines.append(box)
        return lines


@dataclass
class _Hit:
    pattern: str
    page: int
    start: int
    end: int
    boxes: list[_Box]


# --- Patterns of a value -------------------------------------------------------------------


def _words_pattern(text: str, lower: bool = True) -> str | None:
    """Pattern of a text: its letters and digits in order, anything but letters or digits
    between them (spaces, line breaks, hyphens, punctuation). ``lower=False``: the case is
    kept, to be matched against :attr:`_Page.text_case`."""
    tokens = re.findall(rf"{ALNUM}+", fold(text, lower))
    if not tokens:
        return None
    return rf"(?<!{ALNUM})" + SEP.join(re.escape(t) for t in tokens) + rf"(?!{ALNUM})"


def _code_pattern(code: str) -> str | None:
    """A code such as « R01 »: its digits may be read as look-alike letters by the OCR."""
    m = re.fullmatch(r"([A-Za-z]{1,3})(\d{1,3})", code.strip())
    if not m:
        return None
    digits = "".join(OCR_DIGITS.get(d, d) for d in m.group(2))
    return rf"(?<!{ALNUM}){re.escape(fold(m.group(1)))}{digits}(?!{ALNUM})"


def _number_pattern(value: float) -> str:
    """A number as it may be written: decimal comma or point, trailing zeros, thousands
    separated by a space."""
    text = f"{abs(value):.6f}".rstrip("0")
    whole, _, frac = text.partition(".")
    groups: list[str] = []
    while len(whole) > 3:
        groups.insert(0, whole[-3:])
        whole = whole[:-3]
    groups.insert(0, whole)
    number = r"[   ]?".join(groups)
    number += rf"[.,]{frac}0*" if frac else r"(?:[.,]0+)?"
    sign = "-" if value < 0 else ""
    return rf"(?<![\d.,]){sign}{number}(?![\d]|[.,]\d)"


def _date_pattern(value: str) -> str | None:
    m = re.fullmatch(r"(\d{4})-(\d{2})-(\d{2})", value)
    if not m:
        return None
    y, mo, d = m.group(1), int(m.group(2)), int(m.group(3))
    month_names = [name for name, num in MOIS.items() if num == mo]
    forms = [
        rf"{y}-0?{mo}-0?{d}",
        rf"0?{d}[/.\- ]0?{mo}[/.\- ]{y}",
        *(rf"0?{d}(?:er)? {name} {y}" for name in month_names),
    ]
    return r"(?<!\d)(?:" + "|".join(forms) + r")(?!\d)"


def _alnum_count(text: str) -> int:
    return len(re.findall(ALNUM, text))


@dataclass
class _Search:
    patterns: list[str]
    needs_context: bool
    # Patterns matched with their case (short values: « A » is not « à », « C » not « c »).
    case_patterns: list[str] = field(default_factory=list)
    # Without context, a pattern of this set found exactly once in the document is enough.
    unique: frozenset[str] = frozenset()
    ocr_patterns: list[str] | None = None  # instead of ``patterns`` on a scanned page


def _search_for(key: str, value: Any, written_forms: Mapping[str, list[str]]) -> _Search | None:
    """How to look for a value: patterns, and whether it may only be placed by context."""
    if isinstance(value, bool):
        return None
    if isinstance(value, dict):
        number = value.get("valeur")
        if not isinstance(number, int | float) or isinstance(number, bool):
            return None
        unit = _words_pattern(str(value.get("unite") or ""))
        measure = _number_pattern(float(number))
        short = _alnum_count(f"{number:g}") <= SHORT
        if unit and short:  # « 88 » alone is ambiguous, « 88 kWh/m²/an » is not
            return _Search([rf"{measure}\s*{unit}"], needs_context=False)
        if unit:
            measure += rf"(?:\s*{unit})?"
        return _Search([measure], needs_context=short)
    if isinstance(value, int | float):
        return _Search([_number_pattern(float(value))], _alnum_count(f"{value:g}") <= SHORT)
    if not isinstance(value, str):
        return None
    text = value.removeprefix("AUTRE:").strip()
    if key in VOCABULARY_FIELDS and value in written_forms:
        patterns: list[str] = []
        case_patterns: list[str] = []
        unique = set()
        for form in written_forms[value]:
            short = _alnum_count(form) <= SHORT
            written = _words_pattern(form, lower=not short)
            if written is None:
                continue
            written = NEGATED + written if value == "PRESENCE" else written
            (case_patterns if short else patterns).append(written)
            if form in SELF_EVIDENT:
                unique.add(written)
        for phrase in PHRASES.get((key, value), []):
            sentence = _words_pattern(phrase)
            if sentence:  # long and exact: found once, it is the source of the verdict
                patterns.append(sentence)
                unique.add(sentence)
        return _Search(patterns, True, unique=frozenset(unique), case_patterns=case_patterns)
    code = _code_pattern(text) if key == "code" else None
    if code:
        exact = _words_pattern(text)
        assert exact is not None  # a code has letters and digits
        return _Search([exact], needs_context=False, ocr_patterns=[code])
    date = _date_pattern(text)
    if date:
        return _Search([date], needs_context=False)
    if _alnum_count(text) <= SHORT:
        cased = _words_pattern(text, lower=False)
        return _Search([], needs_context=True, case_patterns=[cased]) if cased else None
    pattern = _words_pattern(text)
    return _Search([pattern], needs_context=False) if pattern else None


def _find(pages: list[_Page], search: _Search) -> list[_Hit]:
    hits: list[_Hit] = []
    for page in pages:
        patterns = search.patterns
        if page.ocr and search.ocr_patterns is not None:
            patterns = search.ocr_patterns
        runs = [(p, page.text) for p in patterns]
        runs += [(p, page.text_case) for p in search.case_patterns]
        for pattern, text in runs:
            for m in re.finditer(pattern, text):
                if any(
                    h.page == page.number and m.start() < h.end and h.start < m.end() for h in hits
                ):
                    continue  # a longer form already took these characters (« non exposé »)
                boxes = page.boxes(m.start(), m.end())
                if boxes:
                    hits.append(_Hit(pattern, page.number, m.start(), m.end(), boxes))
    return hits


# --- Choosing among occurrences ------------------------------------------------------------


def _distance(context: _Box, box: _Box) -> tuple[int, float]:
    """How far a value is from its context: first whether it sits on the context's line (a
    label and its value, a row of a grid), then the distance, rows counting more than
    columns and a value above its context being unlikely (labels come first)."""
    if context.page != box.page:
        return (2, float("inf"))
    gap_x = max(box.x0 - context.x1, context.x0 - box.x1, 0.0)
    gap_y = max(box.top - context.bottom, context.top - box.bottom, 0.0)
    if box.x0 < context.x1 and context.x0 < box.x1 and gap_y == 0.0:
        return (2, float("inf"))  # the « label » is part of the value (« Diag. Hirondelle »)
    if gap_y == 0.0:  # same line: the value follows its label (« Sism.: 3 | Radon: 3 »)
        return (0, gap_x + (LEFT_PENALTY if box.x1 <= context.x0 else 0.0))
    if box.bottom <= context.top:
        return (2, float("inf"))  # a value never comes before its label or its row code
    return (1, HORIZONTAL_WEIGHT * gap_x + VERTICAL_WEIGHT * gap_y)


def _choose(
    hits: list[_Hit], context: list[_Box], search: _Search, row: bool = False
) -> list[_Hit]:
    """Occurrences kept. ``row``: the context is the code of a list row; an ambiguous value
    (« C », « Non exposé ») is then taken on the row's own line only, never from the row
    above or below whose verdict the OCR read when it missed this one."""
    if not hits:
        return []
    if not context:
        if search.needs_context:
            long = [h for h in hits if h.pattern in search.unique]
            return long if len(long) == 1 else []
        return hits
    scored = [(min(_distance(c, h.boxes[0]) for c in context), h) for h in hits]
    rank, best = min(d for d, _ in scored)
    if row and search.needs_context and rank > 0:
        return []
    if best > MAX_CONTEXT_DISTANCE:  # context on another page, or far from every occurrence
        return [] if search.needs_context else hits
    return [h for (r, d), h in scored if r == rank and d <= best + 1.0]


def _label_boxes(pages: list[_Page], key: str, tables: _Tables) -> list[_Box]:
    labels = [
        *tables.reading_labels.get(tables.field_labels.get(key, ""), []),
        *EXTRA_LABELS.get(key, []),
    ]
    boxes: list[_Box] = []
    for label in labels:
        pattern = _words_pattern(label)
        if pattern is None:
            continue
        for hit in _find(pages, _Search([pattern], needs_context=False)):
            boxes.extend(hit.boxes)
    return boxes


def _zones(hits: list[_Hit], pages: list[_Page]) -> list[Zone]:
    size = {p.number: (p.width, p.height) for p in pages}
    return [
        Zone(
            page=b.page,
            x0=round(b.x0, 2),
            top=round(b.top, 2),
            x1=round(b.x1, 2),
            bottom=round(b.bottom, 2),
            largeur_page=size[b.page][0],
            hauteur_page=size[b.page][1],
        )
        for h in hits
        for b in h.boxes
    ]


# --- Entry points --------------------------------------------------------------------------


def values_to_locate(extraction: dict[str, Any]) -> dict[str, Any]:
    """Non-null values of an output that are read in the document, by field path
    (``bien.adresse``, ``resultat.points_controle[2].resultat``, ``bien.surface``)."""
    out: dict[str, Any] = {}

    def walk(node: Any, path: str, key: str) -> None:
        if node is None or node == "" or isinstance(node, bool):
            return
        if isinstance(node, dict) and "valeur" not in node:
            for k, v in node.items():
                if not path and k in SKIPPED_KEYS:
                    continue
                walk(v, f"{path}.{k}" if path else k, k)
        elif isinstance(node, list):
            for i, item in enumerate(node):
                walk(item, f"{path}[{i}]", key)
        elif not isinstance(node, dict) or node.get("valeur") is not None:
            out[path] = node

    walk(extraction, "", "")
    return out


def localiser(pages: list[dict[str, Any]], extraction: dict[str, Any]) -> dict[str, list[Zone]]:
    """Zones where each value of ``extraction`` is written, by field path. ``pages`` are the
    words of the document (:attr:`PdfText.pages`). A value not found has no entry."""
    doc = [_Page.build(i + 1, p) for i, p in enumerate(pages)]
    found: dict[str, list[_Hit]] = {}
    values = values_to_locate(extraction)
    tables = _tables(extraction)
    list_keys = tables.list_keys

    def key_of(path: str) -> str:
        return re.sub(r"\[\d+\]", "", path.rsplit(".", 1)[-1])

    def row_key_path(path: str) -> str | None:
        """Path of the identifying field of the list row ``path`` belongs to, if any."""
        m = re.match(r"^(.*?(\w+)\[\d+\])\.(\w+)$", path)
        if not m or m.group(2) not in list_keys or m.group(3) == list_keys[m.group(2)]:
            return None
        return f"{m.group(1)}.{list_keys[m.group(2)]}"

    # Row keys first: they are the context of the rest of their row.
    ordered = sorted(values, key=lambda p: row_key_path(p) is not None)
    for path in ordered:
        key = key_of(path)
        search = _search_for(key, values[path], tables.written_forms)
        if search is None:
            continue
        hits = _find(doc, search)
        row_key = row_key_path(path)
        if row_key is not None:
            context = [b for h in found.get(row_key, []) for b in h.boxes]
        else:
            context = _label_boxes(doc, key, tables)
        chosen = _choose(hits, context, search, row=row_key is not None)
        if chosen:
            found[path] = chosen
    return {path: _zones(hits, doc) for path, hits in found.items()}
