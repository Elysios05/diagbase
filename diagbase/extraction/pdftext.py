"""PDF text extraction: text layer first (pdfplumber), OCR fallback (tesseract) when a page
has no text. Lines are rebuilt from word positions so that grid rows (control points,
materials) keep their columns, rendered as ``cell | cell | cell``; this helps both the AI
and the deterministic mock extractor."""

from __future__ import annotations

import logging
import math
import os
import re
import shutil
import statistics
import tempfile
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from itertools import pairwise
from pathlib import Path
from typing import Any

from PIL import Image, ImageChops, ImageDraw

from diagbase.pdfium_verrou import PDFIUM

log = logging.getLogger(__name__)

MIN_CHARS_PER_PAGE = 40
OCR_DPI = 300
OCR_TIMEOUT_S = 60
# Tesseract is multi-threaded (OpenMP): several workers each spawning N threads thrash the
# CPU (minutes per page). One thread per OCR process scales with the number of workers.
os.environ.setdefault("OMP_THREAD_LIMIT", "1")


def _default_parallel_reads() -> int:
    """One tesseract process per CPU this process may use, at most the 3 readings of a page.
    A worker handles one report at a time, so this never runs more tesseract processes than
    CPUs; on a single CPU the readings stay sequential."""
    try:
        cpus = len(os.sched_getaffinity(0))
    except AttributeError:  # not on Linux
        cpus = os.cpu_count() or 1
    return max(1, min(3, cpus))


def parallel_reads() -> int:
    """Tesseract readings of one scanned page run at the same time:
    ``DIAGBASE_OCR_LECTURES_PARALLELES`` (1 to 3), else :func:`_default_parallel_reads`.
    The text is the same whatever the value: only the waiting time changes."""
    raw = os.environ.get("DIAGBASE_OCR_LECTURES_PARALLELES", "").strip()
    if raw.isdigit() and int(raw) >= 1:
        return min(3, int(raw))
    return _default_parallel_reads()


GRID_HEADERS = {
    "code",
    "point",
    "libellé",
    "libelle",
    "résultat",
    "resultat",
    "rés.",
    "res.",
    "localisation",
    "loc.",
    "observation",
    "obs.",
    "matériau",
    "materiau",
    "mat.",
    "risque",
    "exposition",
    "expo.",
}
COLUMN_TOLERANCE = 3.0
# OCR rows: two tesseract lines whose (deskewed) tops differ by less than this are the same
# visual row (grid header cut in two, label and value read as separate blocks). Rows of the
# synthetic forms are >= 11 pt apart.
ROW_TOLERANCE = 4.0
MAX_SKEW = 0.05  # |slope| above this is not a scan skew but a misread line
NOISE = re.compile(r"^[|!¦]+$")  # vertical table borders read as characters
# Rule erasing (third OCR reading), page rendered at OCR_DPI, grey levels 0-255.
INK_LEVEL = 160  # darker = ink (scan speckles are lighter or isolated)
SHADING_LEVEL = 200  # lighter = paper or header shading
PAPER_LEVEL = 246
MIN_RULE_PX = 100  # ~8.5 mm at 300 dpi: longer than any straight stroke of a glyph


@dataclass
class Word:
    text: str
    x0: float
    top: float
    x1: float | None = None  # right edge, when known (OCR boxes)
    conf: float = 100.0  # tesseract confidence (0-100); text layer words are certain
    bottom: float | None = None  # lower edge, when known

    def box(self) -> list[Any]:
        """``[text, x0, top, x1, bottom]`` in PDF points, as stored in :attr:`PdfText.pages`."""
        bottom = self.bottom if self.bottom is not None else self.top + 1
        return [
            self.text,
            round(self.x0, 2),
            round(self.top, 2),
            round(self.right, 2),
            round(bottom, 2),
        ]

    @property
    def right(self) -> float:
        return self.x1 if self.x1 is not None else self.x0 + 1


def _group_lines(words: list[Word], tolerance: float) -> list[list[Word]]:
    lines: list[list[Word]] = []
    for w in sorted(words, key=lambda w: (round(w.top), w.x0)):
        if lines and abs(lines[-1][0].top - w.top) <= tolerance:
            lines[-1].append(w)
        else:
            lines.append([w])
    return [sorted(line, key=lambda w: w.x0) for line in lines]


def _is_header(line: list[Word]) -> bool:
    tokens = {w.text.lower() for w in line}
    return len(tokens & GRID_HEADERS) >= 3


def _signal(line: list[Word]) -> list[Word]:
    """Words without the table borders that OCR reads as « | »."""
    return [w for w in line if not NOISE.match(w.text)]


def render_lines(words: list[Word], line_tolerance: float = 3.0) -> str:
    """Rebuild text; rows below a grid header are split into ``|``-separated cells."""
    return _render(_group_lines(words, line_tolerance))


def _merge_split_headers(lines: list[list[Word]]) -> list[list[Word]]:
    """OCR sometimes cuts a grid header in two lines (« Code | Risque » / « Expo. »)."""
    out: list[list[Word]] = []
    for line in lines:
        tokens = {w.text.lower() for w in _signal(line)}
        if (
            out
            and line
            and tokens <= GRID_HEADERS
            and len({w.text.lower() for w in out[-1]} & GRID_HEADERS) >= 2
        ):
            out[-1] = sorted(out[-1] + line, key=lambda w: w.x0)
        else:
            out.append(line)
    return out


def _render(lines: list[list[Word]]) -> str:
    out: list[str] = []
    columns: list[float] | None = None
    for raw in _merge_split_headers(lines):
        line = _signal(raw) if columns or _is_header(raw) else raw
        if not line:
            continue
        if _is_header(line):
            columns = [w.x0 for w in line if w.text.lower() in GRID_HEADERS]
            out.append(
                " | ".join(w.text for w in line if w.text.lower() in GRID_HEADERS).replace(
                    "Point", "Point de contrôle"
                )
            )
            continue
        if columns and line[0].x0 <= columns[0] + 25 and _looks_like_row(line):
            cells = [""] * len(columns)
            for w in line:
                idx = max(
                    (i for i, x in enumerate(columns) if w.x0 + COLUMN_TOLERANCE >= x), default=0
                )
                cells[idx] = f"{cells[idx]} {w.text}".strip()
            out.append(" | ".join(cells).rstrip(" |"))
            continue
        columns = None
        out.append(" ".join(w.text for w in raw))
    return "\n".join(out)


def render_ocr_data(data: dict[str, list[Any]], scale: float) -> str:
    """Text from tesseract word boxes: tesseract's own line grouping (robust to a slight skew),
    lines on the same visual row merged back, then the same column assignment as the text
    layer for grid rows."""
    rows, _slope = _ocr_rows(data, scale)
    return _render(rows)


def render_best_rows(
    primary: dict[str, list[Any]], secondary: dict[str, list[Any]], scale: float
) -> str:
    """Text of :func:`best_rows`."""
    return _render(best_rows(primary, secondary, scale))


def _ocr_rows(data: dict[str, list[Any]], scale: float) -> tuple[list[list[Word]], float]:
    """Visual rows of a tesseract pass (in PDF points) and the scan skew."""
    groups: dict[tuple[int, int, int], list[Word]] = {}
    for i, text in enumerate(data["text"]):
        conf = float(data["conf"][i])
        if not str(text).strip() or conf < 0:
            continue
        key = (int(data["block_num"][i]), int(data["par_num"][i]), int(data["line_num"][i]))
        left = data["left"][i] * scale
        width = data["width"][i] * scale if "width" in data else None
        top = data["top"][i] * scale
        bottom = top + data["height"][i] * scale if "height" in data else None
        word = Word(str(text), left, top, left + width if width else None, conf, bottom)
        groups.setdefault(key, []).append(word)
    lines = [sorted(g, key=lambda w: w.x0) for g in groups.values()]
    slope = _skew(lines)
    return _merge_rows(lines, slope), slope


def best_rows(
    primary: dict[str, list[Any]], secondary: dict[str, list[Any]], scale: float
) -> list[list[Word]]:
    """Visual rows of ``primary`` where each visual row is replaced by the same row of ``secondary``
    when tesseract is more confident there (mean word confidence of the row).

    ``secondary`` is the reading of the same page with the table rules erased: on some rows
    the rules make tesseract misread the words (« Crae 1 » for « Chambre 1 »), on others the
    rules help it (column limits). Choosing row by row keeps the better reading of each; a
    row is taken whole, never mixed word by word (mixed rows were worse when measured). Rows
    that only ``secondary`` read are ignored: the primary reading decides what is on the page.
    """
    rows, slope = _ocr_rows(primary, scale)
    others, _ = _ocr_rows(secondary, scale)

    def row_y(row: list[Word]) -> float:
        return statistics.fmean(w.top - slope * w.x0 for w in row)

    def score(row: list[Word]) -> float:
        return statistics.fmean(w.conf for w in row)

    def same_row(a: list[Word], b: list[Word]) -> bool:
        if abs(row_y(a) - row_y(b)) > ROW_TOLERANCE:
            return False
        a0, a1 = min(w.x0 for w in a), max(w.right for w in a)
        b0, b1 = min(w.x0 for w in b), max(w.right for w in b)
        return min(a1, b1) - max(a0, b0) > 0.5 * min(a1 - a0, b1 - b0)

    used: set[int] = set()
    out: list[list[Word]] = []
    for row in rows:
        match = next(
            (j for j, other in enumerate(others) if j not in used and same_row(row, other)), None
        )
        if match is None:
            out.append(row)
            continue
        used.add(match)
        out.append(others[match] if score(others[match]) > score(row) else row)
    return sorted(out, key=row_y)


def _skew(lines: list[list[Word]]) -> float:
    """Median slope (pt of drop per pt to the right) of the long lines: the scan rotation."""
    slopes = [
        (line[-1].top - line[0].top) / (line[-1].x0 - line[0].x0)
        for line in lines
        if len(line) >= 3 and line[-1].x0 - line[0].x0 >= 150
    ]
    slopes = [s for s in slopes if abs(s) <= MAX_SKEW]
    return statistics.median(slopes) if slopes else 0.0


def _merge_rows(lines: list[list[Word]], slope: float) -> list[list[Word]]:
    """Merge tesseract lines that sit side by side on the same row once the skew is removed:
    psm 4 often reads a label and its value, or the two halves of a grid header, as separate
    blocks; left alone they end up on separate lines (or in the wrong order)."""

    def row_y(line: list[Word]) -> float:
        return statistics.fmean(w.top - slope * w.x0 for w in line)

    rows: list[list[Word]] = []
    for line in sorted(lines, key=row_y):
        y = row_y(line)
        target = next(
            (
                r
                for r in reversed(rows[-3:])
                if abs(row_y(r) - y) <= ROW_TOLERANCE and not _overlap(r, line)
            ),
            None,
        )
        if target is None:
            rows.append(line)
        else:
            target.extend(line)
            target.sort(key=lambda w: w.x0)
    return rows


def _overlap(a: list[Word], b: list[Word]) -> bool:
    return any(u.x0 < v.right and v.x0 < u.right for u in a for v in b)


def union_ocr_words(
    primary: dict[str, list[Any]], secondary: dict[str, list[Any]], min_conf: float = 80
) -> dict[str, list[Any]]:
    """Add to ``primary`` the confident words of a second tesseract pass that the first one
    did not see at all (no box overlap). Page segmentation modes sometimes drop a whole word
    (« NON » before « EXPOSÉ »): losing a negation flips a verdict, so a word read with high
    confidence by either pass is kept. Added words get their own line numbers and join their
    visual row in :func:`_merge_rows`."""
    keys = ("text", "conf", "block_num", "par_num", "line_num", "left", "top", "width", "height")
    out = {k: list(primary[k]) for k in keys}
    boxes = [
        (out["left"][i], out["top"][i], out["width"][i], out["height"][i])
        for i, t in enumerate(out["text"])
        if str(t).strip()
    ]
    offset = max((int(b) for b in out["block_num"]), default=0) + 1

    def line_of(i: int) -> tuple[int, int, int]:
        b, p, n = (int(secondary[k][i]) for k in ("block_num", "par_num", "line_num"))
        return b, p, n

    new = [
        i
        for i, text in enumerate(secondary["text"])
        if re.search(r"\w", str(text))
        and float(secondary["conf"][i]) >= min_conf / 2
        and not any(
            _box_overlap(tuple(secondary[k][i] for k in ("left", "top", "width", "height")), b)
            for b in boxes
        )
    ]
    # A line is completed only if one of its new words is confident; its less confident
    # neighbours come with it (« 3,5 » read with 92 %, its unit « m² » with 65 %).
    seeds = {line_of(i) for i in new if float(secondary["conf"][i]) >= min_conf}
    for i in new:
        if line_of(i) not in seeds:
            continue
        for k in keys:
            out[k].append(secondary[k][i])
        out["block_num"][-1] = offset + int(secondary["block_num"][i])
    return out


def _box_overlap(a: tuple[Any, ...], b: tuple[Any, ...]) -> bool:
    """True when the boxes share at least 30 % of the smaller one: the same word."""
    w = min(a[0] + a[2], b[0] + b[2]) - max(a[0], b[0])
    h = min(a[1] + a[3], b[1] + b[3]) - max(a[1], b[1])
    if w <= 0 or h <= 0:
        return False
    return bool(w * h >= 0.3 * min(a[2] * a[3], b[2] * b[3]))


def _looks_like_row(line: list[Word]) -> bool:
    first = line[0].text
    return not first.lower().startswith("document") and len(line) >= 2


def _page_words(
    width: float, height: float, lines: list[list[Word]], ocr: bool = False
) -> dict[str, Any]:
    """Words of a page with their boxes, in reading order (see :attr:`PdfText.pages`)."""
    return {
        "largeur": round(width, 2),
        "hauteur": round(height, 2),
        "ocr": ocr,
        "mots": [w.box() for line in lines for w in line],
    }


def _text_layer(path: Path) -> tuple[list[str], list[dict[str, Any]]]:
    """Text of each page and its words with their boxes."""
    import pdfplumber

    pages: list[str] = []
    boxes: list[dict[str, Any]] = []
    with pdfplumber.open(path) as pdf:
        for page in pdf.pages:
            words = [
                Word(
                    w["text"],
                    float(w["x0"]),
                    float(w["top"]),
                    float(w["x1"]),
                    bottom=float(w["bottom"]),
                )
                for w in page.extract_words(keep_blank_chars=False, use_text_flow=False)
            ]
            lines = _group_lines(words, 3.0)
            pages.append(_render(lines))
            boxes.append(_page_words(float(page.width), float(page.height), lines))
    return pages, boxes


SCAN_READINGS = ("tesseract", "docling", "meilleure")


def scan_reading() -> str:
    """How scanned pages are read: ``DIAGBASE_LECTURE_SCAN`` = ``tesseract`` (default, the three
    tesseract readings of :func:`_ocr_page`), ``docling`` (layout and tables by Docling, extra
    ``.[layout]``) or ``meilleure`` (both, the one giving more fields kept page by page). An
    unknown value means ``tesseract``."""
    raw = os.environ.get("DIAGBASE_LECTURE_SCAN", "").strip().lower()
    if raw and raw not in SCAN_READINGS:
        log.warning("DIAGBASE_LECTURE_SCAN=%r unknown: tesseract reading", raw)
    return raw if raw in SCAN_READINGS else "tesseract"


def reading_score(text: str) -> int:
    """Fields a reading of a page gives: ``label : value`` pairs plus table rows. Used to keep
    the better of two readings of the same page."""
    from diagbase.extraction.lecture_mock import reading_document

    rows = sum(1 for line in text.splitlines() if " | " in line)
    return len(reading_document(text).kv) + rows


# Readings actually kept for the scanned pages read by this process (``tesseract``,
# ``docling``, ``repli`` = Docling asked but tesseract used): for the measurement (#108).
readings_used: Counter[str] = Counter()


def _read_scanned_page(
    path: Path, index: int, lang: str, reading: str
) -> tuple[str, dict[str, Any]]:
    """One scanned page read as :func:`scan_reading` asks. Docling missing or failing: the
    tesseract reading (logged, the text stays the usual one)."""
    if reading == "tesseract":
        readings_used["tesseract"] += 1
        return _ocr_page(path, index, lang)
    from diagbase.extraction import lecture_docling

    if not lecture_docling.docling_available():
        log.warning("DIAGBASE_LECTURE_SCAN=%s but Docling is not installed: tesseract", reading)
        readings_used["repli"] += 1
        return _ocr_page(path, index, lang)
    try:
        docling = lecture_docling.read_page(path, index, lang)
    except Exception:
        log.exception("Docling reading of page %s failed: tesseract", index + 1)
        readings_used["repli"] += 1
        return _ocr_page(path, index, lang)
    if reading == "docling":
        readings_used["docling"] += 1
        return docling
    tesseract = _ocr_page(path, index, lang)
    # Tie: tesseract, the measured reading.
    best = "docling" if reading_score(docling[0]) > reading_score(tesseract[0]) else "tesseract"
    readings_used[best] += 1
    return docling if best == "docling" else tesseract


def ocr_available() -> bool:
    return shutil.which("tesseract") is not None


def erase_rules(image: Image.Image) -> Image.Image:
    """Grey copy of a page image without its table rules nor its light grey (header shading).

    A rule is a straight run of ink longer than any glyph stroke (:data:`MIN_RULE_PX`),
    found row by row (horizontal rules) then column by column (vertical rules) with a regular
    expression over the pixel bytes: Pillow only, fast enough (< 1 s a page). The ink is
    grown by one pixel first, so that a thin rule of a slightly rotated scan stays one long
    run. Pages without rules get the light grey cleaning only: measured, that alone gives
    tesseract a useful second opinion on some form pages."""
    gray = image.convert("L")
    ink = _min3x3(gray.point(lambda v: 0 if v < INK_LEVEL else 255))
    horizontal = _ink_runs(ink)
    vertical = _ink_runs(ink.transpose(Image.Transpose.TRANSPOSE))
    out = gray.point(lambda v: PAPER_LEVEL if v >= SHADING_LEVEL else v)
    draw = ImageDraw.Draw(out)
    for y, x0, x1 in horizontal:
        draw.rectangle((x0, y - 1, x1, y + 1), fill=PAPER_LEVEL)
    for x, y0, y1 in vertical:
        draw.rectangle((x - 1, y0, x + 1, y1), fill=PAPER_LEVEL)
    return out


def _min3x3(image: Image.Image) -> Image.Image:
    """Same pixels as ``image.filter(ImageFilter.MinFilter(3))`` (edges repeated), 3 to 4
    times faster: the minimum of a 3x3 square is the minimum over 3 rows of the minimum over
    3 columns, and each is two ``ImageChops.darker`` with the image shifted by one pixel."""
    return _min3_rows(_min3_columns(image))


def _min3_columns(image: Image.Image) -> Image.Image:
    """Minimum of each pixel and its left and right neighbours (edge pixel repeated)."""
    width, height = image.size
    if width < 2:
        return image.copy()
    left = image.copy()  # left[x] = image[x - 1]
    left.paste(image.crop((0, 0, width - 1, height)), (1, 0))
    right = image.copy()  # right[x] = image[x + 1]
    right.paste(image.crop((1, 0, width, height)), (0, 0))
    return ImageChops.darker(image, ImageChops.darker(left, right))


def _min3_rows(image: Image.Image) -> Image.Image:
    """Minimum of each pixel and its upper and lower neighbours (edge pixel repeated)."""
    width, height = image.size
    if height < 2:
        return image.copy()
    up = image.copy()  # up[y] = image[y - 1]
    up.paste(image.crop((0, 0, width, height - 1)), (0, 1))
    down = image.copy()  # down[y] = image[y + 1]
    down.paste(image.crop((0, 1, width, height)), (0, 0))
    return ImageChops.darker(image, ImageChops.darker(up, down))


def _ink_runs(ink: Image.Image) -> list[tuple[int, int, int]]:
    """(row, start, end) of every horizontal run of ink at least MIN_RULE_PX long."""
    width, height = ink.size
    data = ink.tobytes()
    rule = re.compile(rb"\x00{%d,}" % MIN_RULE_PX)
    return [
        (y, m.start() - y * width, m.end() - y * width)
        for y in range(height)
        for m in rule.finditer(data, y * width, (y + 1) * width)
    ]


# Deskewing (issue #123). Scans rotated by more than ~1 degree put the verdict at the right of
# a grid row level with the code of the next row: tesseract then reads rows with the wrong
# verdict (inverted). Such pages are straightened before OCR. Below DESKEW_MIN_DEG the page is
# left untouched (rows are already re-assembled by :func:`_merge_rows`), so lightly rotated
# scans give exactly the same text as before.
DESKEW_MIN_DEG = 1.5
DESKEW_MAX_DEG = 6.0


def _alignment(ink: Image.Image, angle: float) -> float:
    """How sharply the text lines of ``ink`` (ink = 255) stand out once rotated by ``angle``:
    the sum of squared differences between the ink of successive pixel rows (projection
    profile). Highest when the lines are horizontal."""
    rotated = ink.rotate(angle, resample=Image.Resampling.BILINEAR, fillcolor=0)
    profile = rotated.resize((1, rotated.height), Image.Resampling.BOX).tobytes()
    return float(sum((a - b) ** 2 for a, b in pairwise(profile)))


def estimate_skew(image: Image.Image) -> float:
    """Angle in degrees (Pillow's ``rotate`` convention) that makes the text lines of a grey
    page horizontal; 0.0 when no angle within :data:`DESKEW_MAX_DEG` does better than none.
    Coarse search (0.5 degree steps) on a reduced image, then 0.1 and 0.05 degree steps. A
    coarse angle of at most 0.5 degree (true angle below ~0.75, far from
    :data:`DESKEW_MIN_DEG`) is returned as is: lightly rotated pages cost one coarse search."""
    grey = image.convert("L")
    coarse = grey.reduce(6).point(lambda p: 255 if p < INK_LEVEL else 0)
    fine = grey.reduce(3).point(lambda p: 255 if p < INK_LEVEL else 0)
    steps = int(DESKEW_MAX_DEG * 2)
    best = max((i / 2 for i in range(-steps, steps + 1)), key=lambda a: _alignment(coarse, a))
    if abs(best) <= 0.5:
        return best
    best = max((best + i / 10 for i in range(-5, 6)), key=lambda a: _alignment(fine, a))
    best = max((best + i / 20 for i in range(-2, 3)), key=lambda a: _alignment(fine, a))
    if _alignment(fine, best) <= _alignment(fine, 0.0):
        return 0.0
    return round(best, 2)


def deskew(image: Image.Image) -> tuple[Image.Image, float]:
    """``image`` straightened, and the angle applied (0.0: image returned unchanged)."""
    angle = estimate_skew(image)
    if abs(angle) < DESKEW_MIN_DEG:
        return image, 0.0
    paper = 255 if image.mode == "L" else (255, 255, 255)
    return image.rotate(angle, resample=Image.Resampling.BICUBIC, fillcolor=paper), angle


def unrotate_words(
    rows: list[list[Word]], angle: float, width: float, height: float
) -> list[list[Word]]:
    """Boxes of words read on a page straightened by ``angle`` (:func:`deskew`), put back on
    the page as it is in the PDF (``width`` x ``height`` points): each box becomes the box
    around its four corners rotated back about the page centre."""
    if not angle:
        return rows
    # Pillow rotates counter-clockwise as seen on screen (y axis pointing down): undoing it
    # turns each point clockwise on screen by ``angle`` about the centre.
    rad = math.radians(angle)
    cos, sin = math.cos(rad), math.sin(rad)
    cx, cy = width / 2, height / 2

    def back(x: float, y: float) -> tuple[float, float]:
        dx, dy = x - cx, y - cy
        return cx + dx * cos - dy * sin, cy + dx * sin + dy * cos

    out: list[list[Word]] = []
    for row in rows:
        new_row: list[Word] = []
        for w in row:
            bottom = w.bottom if w.bottom is not None else w.top + 1
            corners = [back(x, y) for x in (w.x0, w.right) for y in (w.top, bottom)]
            xs, ys = [c[0] for c in corners], [c[1] for c in corners]
            new_row.append(Word(w.text, min(xs), min(ys), max(xs), w.conf, max(ys)))
        out.append(new_row)
    return out


def grey_if_colourless(image: Image.Image) -> Image.Image:
    """One grey channel instead of three when every pixel is grey (R = G = B), as on a black
    and white scan: the same pixels, hence the same tesseract output, read about a quarter
    faster. A page with any colour is returned unchanged."""
    if image.mode != "RGB":
        return image
    red, green, blue = image.split()
    if ImageChops.difference(red, green).getbbox() or ImageChops.difference(red, blue).getbbox():
        return image
    return red


def _ocr_page(path: Path, index: int, lang: str) -> tuple[str, dict[str, Any]]:
    """Text of a scanned page and the words it was built from (boxes in PDF points)."""
    import pypdfium2 as pdfium
    import pytesseract

    with PDFIUM:
        pdf = pdfium.PdfDocument(str(path))
        try:
            width, height = pdf[index].get_size()
            image = grey_if_colourless(pdf[index].render(scale=OCR_DPI / 72).to_pil().copy())
        finally:
            pdf.close()
    image, angle = deskew(image)
    if angle:
        log.info("scanned page %s of %s straightened by %.2f degrees", index + 1, path, angle)
    # psm 4 (one column of variable-size text) copes best with skewed scans; psm 6 (one
    # uniform block) keeps dotted-leader forms together. Keep the one with more fields, plus
    # the confident words that only the other pass read. A third reading, without the table
    # rules (psm 4: measured as good as psm 4 + 6 here), is kept row by row where tesseract
    # is more confident (:func:`best_rows`).
    from diagbase.extraction.lecture_mock import reading_document

    def read(img_path: str, psm: int) -> dict[str, list[Any]] | None:
        try:
            data: dict[str, list[Any]] = pytesseract.image_to_data(
                img_path,
                lang=lang,
                config=f"--psm {psm}",
                timeout=OCR_TIMEOUT_S,
                output_type=pytesseract.Output.DICT,
            )
        except RuntimeError:  # pytesseract raises RuntimeError on timeout
            log.warning("OCR psm %s timed out after %s s", psm, OCR_TIMEOUT_S)
            return None
        return data

    # Each image is written once, as an uncompressed TIFF: same pixels, hence the same
    # tesseract output as the PNG pytesseract would write for every reading, without the PNG
    # compression (and tesseract reads it faster). The three readings run side by side when
    # several CPUs are available (:func:`parallel_reads`); the result does not depend on it.
    with (
        tempfile.TemporaryDirectory(prefix="diagbase_ocr_") as tmp,
        ThreadPoolExecutor(max_workers=parallel_reads()) as pool,
    ):
        page_file = str(Path(tmp) / "page.tif")
        image.save(page_file, format="TIFF", compression="raw")
        first = [pool.submit(read, page_file, psm) for psm in (4, 6)]
        erased_file = str(Path(tmp) / "sans_traits.tif")
        erase_rules(image).save(erased_file, format="TIFF", compression="raw")
        third_reading = pool.submit(read, erased_file, 4)
        readings = [f.result() for f in first]
        third = third_reading.result()

    scale = 72 / OCR_DPI  # back to PDF points, same geometry as the text layer
    passes = [
        (len(reading_document(render_ocr_data(data, scale)).kv), data)
        for data in readings
        if data is not None
    ]
    if not passes:
        return "", _page_words(width, height, [], ocr=True)
    passes.sort(key=lambda p: -p[0])  # stable: psm 4 wins a tie
    best = passes[0][1]
    for _, other in passes[1:]:
        best = union_ocr_words(best, other)
    rows = _ocr_rows(best, scale)[0] if third is None else best_rows(best, third, scale)
    located = unrotate_words(rows, angle, width, height)
    return _render(rows), _page_words(width, height, located, ocr=True)


def render_page_heads(
    path: Path, indices: list[int], fraction: float = 0.3, dpi: int = OCR_DPI
) -> list[Image.Image]:
    """Grey images of the top ``fraction`` of the given pages (from 0), for :func:`ocr_head`.

    Only this band is rendered. pdfium is not thread-safe: call this from one thread, then
    read the images side by side."""
    import pypdfium2 as pdfium

    images: list[Image.Image] = []
    with PDFIUM:
        pdf = pdfium.PdfDocument(str(path))
        try:
            for index in indices:
                page = pdf[index]
                height = page.get_size()[1]
                # crop = (left, bottom, right, top) in PDF points, cut off the rendered page.
                crop = (0, height * (1 - fraction), 0, 0)
                bitmap = page.render(scale=dpi / 72, crop=crop, grayscale=True)
                images.append(bitmap.to_pil().copy())
                page.close()
        finally:
            pdf.close()
    return images


def ocr_head(image: Image.Image, lang: str = "fra", dpi: int = OCR_DPI) -> str:
    """Text of the top of a scanned page (:func:`render_page_heads`), read once (psm 4), to
    split a bundle at deposit time: a fraction of the cost of :func:`_ocr_page` (three
    readings of the whole page). Empty text when tesseract times out."""
    import pytesseract

    with tempfile.TemporaryDirectory(prefix="diagbase_ocr_") as tmp:
        band_file = str(Path(tmp) / "haut.tif")
        image.save(band_file, format="TIFF", compression="raw")
        try:
            data: dict[str, list[Any]] = pytesseract.image_to_data(
                band_file,
                lang=lang,
                config="--psm 4",
                timeout=OCR_TIMEOUT_S,
                output_type=pytesseract.Output.DICT,
            )
        except RuntimeError:  # pytesseract raises RuntimeError on timeout
            log.warning("OCR of a page head timed out after %s s", OCR_TIMEOUT_S)
            return ""
    return render_ocr_data(data, 72 / dpi)


@dataclass
class PdfText:
    texte: str
    ocr_utilise: bool
    alertes: list[str]
    nb_pages: int
    # Words of each PDF page with their boxes, for the localisation of the extracted values:
    # ``{"largeur": .., "hauteur": .., "ocr": bool, "mots": [[text, x0, top, x1, bottom], ...]}``
    # in PDF
    # points, origin top left, reading order. ``None`` for a Word document.
    pages: list[dict[str, Any]] | None = None


def extract_text(path: Path, ocr_enabled: bool = True, lang: str = "fra") -> PdfText:
    alertes: list[str] = []
    boxes: list[dict[str, Any]] = []
    try:
        pages, boxes = _text_layer(path)
    except Exception as exc:  # unreadable PDF: try OCR on the rendered pages
        log.warning("text layer unreadable for %s: %s", path, exc)
        alertes.append(f"couche texte illisible : {exc}")
        pages = []
    if not pages:
        try:
            import pypdfium2 as pdfium

            with PDFIUM:
                doc = pdfium.PdfDocument(str(path))
                pages = [""] * len(doc)
                sizes = [doc[i].get_size() for i in range(len(doc))]
                doc.close()
            boxes = [_page_words(w, h, []) for w, h in sizes]
        except Exception as exc:
            return PdfText("", False, [*alertes, f"PDF illisible : {exc}"], 0)
    ocr_used = False
    reading = scan_reading()
    for i, page_text in enumerate(pages):
        if len(page_text.strip()) >= MIN_CHARS_PER_PAGE:
            continue
        if not ocr_enabled:
            alertes.append(f"page {i + 1} sans texte (OCR désactivé)")
            continue
        if not ocr_available():
            alertes.append(f"page {i + 1} sans texte et tesseract absent : OCR impossible")
            continue
        try:
            pages[i], boxes[i] = _read_scanned_page(path, i, lang, reading)
            ocr_used = True
        except Exception as exc:
            alertes.append(f"OCR en échec page {i + 1} : {exc}")
    if ocr_used:
        alertes.append("texte obtenu par OCR : valeurs à vérifier")
    texte = "\n\n".join(f"[page {i + 1}]\n{t}" for i, t in enumerate(pages))
    return PdfText(texte, ocr_used, alertes, len(pages), boxes)
