"""Generic part of the deterministic reader used by the ``mock`` provider (no network, no key).

A domain's mock reader (``ExtractionSpec.read_mock``, e.g. ``domaines/immobilier/extraction.py``)
reads the text produced by :mod:`diagbase.extraction.pdftext` (text layer or OCR) with the
tools of this module: French dates and measures, OCR clean-up, coded grid rows, the
key/value :class:`Document` built from the domain's labels, and the scan rules that leave an
unreadable verdict empty with an alert instead of guessing it.

Leaf module: it imports only :mod:`diagbase.normalisation`, and reads the domain registry in
:func:`read` and :func:`reading_document` only (never when it is loaded), so a domain can
import it without a cycle.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from diagbase.normalisation import strip_accents

MOIS = {
    "janvier": 1,
    "fevrier": 2,
    "mars": 3,
    "avril": 4,
    "mai": 5,
    "juin": 6,
    "juillet": 7,
    "aout": 8,
    "septembre": 9,
    "octobre": 10,
    "novembre": 11,
    "decembre": 12,
}


def read(texte: str, code: str, ocr: bool = False) -> dict[str, Any]:
    """Mock reading of ``texte`` as a document of type ``code``: the reader of its domain."""
    from diagbase.domaines import domain_of_type

    return domain_of_type(code).extraction.read_mock(texte, code, ocr)


def reading_document(texte: str) -> Document:
    """Key/value view of ``texte`` with the reading conventions of every domain (labels,
    abbreviations, wrapped bullets), for a text whose type is not known yet: how many fields
    a reading of a scanned page gives (:mod:`diagbase.extraction.pdftext`)."""
    from diagbase.domaines import DOMAINES

    specs = [d.extraction for d in DOMAINES.values()]
    labels: dict[str, list[str]] = {}
    for spec in specs:
        for key, labs in spec.reading_labels.items():
            labels.setdefault(key, labs)
    return Document(
        texte,
        labels,
        frozenset(lab for spec in specs for lab in spec.compact_labels),
        tuple(start for spec in specs for start in spec.wrap_continuations),
        tuple(start for spec in specs for start in spec.wrap_stops),
    )


def fold(text: str) -> str:
    return strip_accents(text).lower().strip()


def clean_ocr(text: str) -> str:
    t = re.sub(r"\bm(?:°\?|2\?|°|\?|\*)(?![A-Za-z0-9])", "m²", text)
    t = re.sub(r"\bcm(?:°\?|2\?|°|\?)(?![A-Za-z0-9])", "cm²", t)
    t = re.sub(r"\bug/cm", "µg/cm", t)
    t = t.replace("’", "'").replace("‘", "'")
    t = re.sub(r"\bCI\. ", "Cl. ", t)  # « Cl. » (classe) read with a capital I
    return t


def parse_mesure(raw: str | None) -> dict[str, Any] | None:
    if not raw:
        return None
    m = re.search(r"([+-]?\d[\d\s ]*(?:[.,]\d+)?)\s*([^\s|]*(?:\s?[^\s|]*)?)", raw.strip())
    if not m:
        return None
    number = m.group(1).replace(" ", "").replace(" ", "").replace(",", ".")
    try:
        valeur = float(number)
    except ValueError:
        return None
    unite = m.group(2).strip().rstrip(".,;") or None
    if unite and not re.search(r"[a-zA-Zµ²]", unite):
        unite = None
    return {"valeur": valeur, "unite": unite}


def parse_date(raw: str | None) -> str | None:
    if not raw:
        return None
    raw = raw.strip()
    m = re.search(r"(\d{4})-(\d{2})-(\d{2})", raw)
    if m:
        return f"{m.group(1)}-{m.group(2)}-{m.group(3)}"
    m = re.search(r"(\d{1,2})[/.](\d{1,2})[/.](\d{4})", raw)
    if m:
        return f"{m.group(3)}-{int(m.group(2)):02d}-{int(m.group(1)):02d}"
    m = re.search(r"(\d{1,2})(?:er)?\s+([A-Za-zéûÉÛ]+)\s+(\d{4})", raw)
    if m and fold(m.group(2)) in MOIS:
        return f"{m.group(3)}-{MOIS[fold(m.group(2))]:02d}-{int(m.group(1)):02d}"
    return None


CHECKBOX = re.compile("[☐☑☒]")
PUNCT_ONLY = re.compile(r"^[\W_]*$")


def normalize_code(raw: str, letters: str) -> str | None:
    """« Go01 », « RO1 », « -G04. », « E 03 » -> « G01 », « R01 », « G04 », « E03 ».
    Codes have two digits: a single one (« RO ») cannot tell R01 from R09 -> None."""
    m = re.match(rf"^[\W_]*([{letters}])\s*([0-9oOIl|S]{{1,3}})[\W_]*$", raw.strip())
    if not m or len(m.group(2)) < 2 or not re.search(r"[0-9oO]", m.group(2)):
        return None
    digits = m.group(2).translate(str.maketrans("oOIl|S", "001115"))
    # Three characters: one glyph read twice. « 0O2 », « o01 » -> 02, 01 whichever is the
    # extra one; « Ol1 » is E01 with the « 1 » doubled or E11 with a stray « O »: unreadable
    # (#123: E01's verdict was attached to an invented E11).
    if len(digits) == 3 and digits[1] == digits[2] != digits[0]:
        return None
    digits = digits[-2:].rjust(2, "0")
    return f"{m.group(1)}{digits}"


def split_row(line: str, letters: str) -> tuple[str, list[str]] | None:
    """A grid row: (code, cleaned cells after the code), tolerant to OCR border noise."""
    cells = [c.strip(" .:-;'\"") for c in line.split("|")]
    if not cells:
        return None
    first = cells[0]
    code = normalize_code(first, letters)
    rest = cells[1:]
    if code is None:  # code glued to the label: « RO1 Inondation »
        m = re.match(rf"^([\W_]*[{letters}]\s*[0-9oOIl]{{1,3}})[\W_]*\s+(.+)$", first)
        if not m or normalize_code(m.group(1), letters) is None:
            return None
        code = normalize_code(m.group(1), letters)
        rest = [m.group(2), *rest]
    assert code is not None
    return code, rest


BULLET_START = re.compile(r"^[-–—=_]+\s")  # OCR may read the dash as « = » / « _ »


COMPACT_SEGMENT = re.compile(r"(?:^|\|)\s*[^:|]{1,25}:\s*[^\s|]")
NOISE_TOKEN = re.compile(r"^(?:[^\w]+|[a-zé])$")


def clean_value(value: str) -> str:
    """Value of a « Label   value » line read by OCR: the table borders become « | » and
    specks become stray marks (« ‘ | LYS-22-5660 | », « - A34 », « c ‘Montclair »). Keep the
    last bordered cell that has content, then drop leading / trailing marks."""
    if "|" in value:
        cells = [c.strip() for c in value.split("|")]
        value = next((c for c in reversed(cells) if re.search(r"\w", c)), value)
    tokens = value.split()
    while tokens and NOISE_TOKEN.match(tokens[0]) and tokens[0] != "à":
        tokens.pop(0)
    while tokens and re.fullmatch(r"[^\w]+", tokens[-1]):
        tokens.pop()
    return " ".join(tokens).lstrip("'").strip(" :")


def _is_bullet(line: str) -> bool:
    """« – E03 - Libellé : … »: a dash, then an inner « - » separator. A lone OCR speck read
    as a dash before an ordinary line (« - Cadastre XP 0075 ») is not a bullet."""
    return bool(BULLET_START.match(line) and re.search(r"\S\s+[-–—]\s+\S", line[2:]))


# Next bullet whose dash OCR read as other punctuation (« . — G07 - Étanchéité … »): never
# the continuation of the bullet above (#126: it was glued to it and lost).
CODED_BULLET = re.compile(r"^[\W_]*[A-Z]\s?[0-9oOIlS]{2,3}\s*[-–—]\s")


def _merge_wrapped(
    lines: list[str], continuations: tuple[str, ...] = (), stops: tuple[str, ...] = ()
) -> list[str]:
    """Narrative bullets wrap over several lines: glue the continuation back.

    ``continuations``: starts of a line always glued to the bullet above; ``stops``: starts of
    a line never glued (a page footer). Both come from the domain's mock reader."""
    out: list[str] = []
    never = ("[page", *stops)
    for line in lines:
        if (
            out
            and _is_bullet(out[-1])
            and not BULLET_START.match(line)
            and not CODED_BULLET.match(line)
            and not line.startswith(never)
            and not out[-1].rstrip(" |").endswith(".")
        ) or (
            out and _is_bullet(out[-1]) and (line[:1].islower() or line.startswith(continuations))
        ):
            out[-1] = f"{out[-1].rstrip(' |')} {line}"
        else:
            out.append(line)
    return out


class Document:
    """Key/value view of the text, built from three label conventions.

    ``labels``: field -> ways a document writes its label (longest first is enforced here);
    ``compact_only``: labels (abbreviations) that only count when followed by a colon;
    ``wrap_continuations`` / ``wrap_stops``: see :func:`_merge_wrapped`."""

    def __init__(
        self,
        texte: str,
        labels: Mapping[str, list[str]],
        compact_only: frozenset[str] | set[str] = frozenset(),
        wrap_continuations: tuple[str, ...] = (),
        wrap_stops: tuple[str, ...] = (),
    ) -> None:
        self.compact_only = compact_only
        # A checkbox line (Word forms: « Radon ☒ Oui ☐ Non ») is never read: which box is
        # ticked is left to the reader of the document (alert raised by the Word reader).
        self.texte = "\n".join(
            ln for ln in clean_ocr(texte).splitlines() if not CHECKBOX.search(ln)
        )
        self.lines = _merge_wrapped(
            [ln.strip() for ln in self.texte.splitlines() if ln.strip()],
            wrap_continuations,
            wrap_stops,
        )
        self.flat = re.sub(r"\s+", " ", self.texte)
        self.kv: dict[str, str] = {}
        self.source_line: dict[str, str] = {}
        sorted_labels = sorted(
            ((lab, f) for f, labs in labels.items() for lab in labs), key=lambda x: -len(x[0])
        )
        for line in self.lines:
            if len(COMPACT_SEGMENT.findall(line)) >= 2:  # compact « Abbr.: value | Abbr.: value »
                for seg in line.split("|"):
                    self._match(seg.strip(), sorted_labels, line, require_colon=True)
                continue
            # OCR specks / table borders before the label: « . Classe énergie | F »
            leader = re.sub(r"\s*\.{3,}\s*", " :: ", re.sub(r"^[^\w(]+\s*", "", line))
            self._match(leader, sorted_labels, line, require_colon=False)

    def _match(
        self, seg: str, labels: list[tuple[str, str]], line: str, require_colon: bool
    ) -> None:
        for label, field in labels:
            if not seg.startswith(label):
                continue
            rest = seg[len(label) :]
            sep = re.match(r"^\s*(::|:)?\s*", rest)
            assert sep is not None
            if (require_colon or label in self.compact_only) and not sep.group(1):
                continue
            if not sep.group(0) and rest[:1].isalnum():
                continue  # « Lot » must not match « Localisation »
            value = rest[sep.end() :].strip(" :|")
            if not require_colon:
                value = clean_value(value)
            if value and field not in self.kv:
                self.kv[field] = value
                self.source_line[field] = line
            return

    def get(self, field: str) -> str | None:
        return self.kv.get(field)

    def search(self, pattern: str, flags: int = re.IGNORECASE) -> re.Match[str] | None:
        return re.search(pattern, self.flat, flags)

    def line_with(self, needle: str) -> str | None:
        n = fold(needle)
        return next((ln for ln in self.lines if n in fold(ln)), None)


#: Prefix of the alert raised when a verdict read by OCR is left empty (goes to review).
UNREADABLE_VERDICT = "verdict illisible : "
# Item key used in the alert when the code of a row cannot be read: the row cannot be
# attached to any point, so the verdict stays blocking until a reviewer decides.
UNREADABLE_KEY = "illisible"


def clear_unreadable_verdicts(
    resultat: dict[str, Any],
    scalars: Iterable[str],
    lists: Iterable[tuple[str, str, str]],
) -> list[str]:
    """Empty every « AUTRE: … » verdict and return one alert per emptied field.

    ``scalars``: verdict fields of ``resultat``; ``lists``: (list, item key, verdict key).
    On a scan, a verdict outside the controlled vocabulary is a reading error far more often
    than an unusual written value: keeping it would put a wrong decision in the base."""
    alertes: list[str] = []

    def unreadable(value: Any) -> bool:
        return isinstance(value, str) and value.startswith("AUTRE")

    for name in scalars:
        if unreadable(resultat.get(name)):
            lu = resultat[name][6:].strip()
            resultat[name] = None
            alertes.append(f"{UNREADABLE_VERDICT}resultat.{name} (lu « {lu} »)")
    for name, key, verdict in lists:
        for item in resultat.get(name) or []:
            if unreadable(item.get(verdict)):
                lu = item[verdict][6:].strip()
                item[verdict] = None
                alertes.append(
                    f"{UNREADABLE_VERDICT}resultat.{name}[{item.get(key)}].{verdict} (lu « {lu} »)"
                )
    return alertes


def clear_contradictions(
    resultat: dict[str, Any], unique_key_lists: Iterable[tuple[str, str, str]]
) -> list[str]:
    """One item per code, verdict emptied with an alert when OCR read the same code twice
    with different verdicts (« R06 … NON EXPOSÉ » and « R06 … EXPOSÉ », issue #123): which
    one is on the page cannot be told, so neither is kept.

    ``unique_key_lists``: (list, item key, verdict key) of the lists whose item key is unique
    in a report (a code): two items with the same key are two readings of one row."""
    alertes: list[str] = []
    for name, key, verdict in unique_key_lists:
        items = resultat.get(name)
        if not isinstance(items, list):
            continue
        kept: list[Any] = []
        first: dict[str, dict[str, Any]] = {}
        seen: dict[str, set[str]] = {}
        for item in items:
            cle = item.get(key) if isinstance(item, dict) else None
            if not cle or cle == UNREADABLE_KEY:
                kept.append(item)
                continue
            if cle not in first:
                first[cle] = item
                kept.append(item)
            elif not first[cle].get("libelle") and item.get("libelle"):
                first[cle]["libelle"] = item["libelle"]
            if item.get(verdict) is not None:
                seen.setdefault(cle, set()).add(str(item[verdict]))
        for cle, verdicts in seen.items():
            if len(verdicts) > 1:
                first[cle][verdict] = None
                lu = " / ".join(sorted(verdicts))
                alertes.append(
                    f"{UNREADABLE_VERDICT}resultat.{name}[{cle}].{verdict} (lu « {lu} »)"
                )
        resultat[name] = kept
    return alertes


def unread_scalars(
    doc: Document,
    resultat: dict[str, Any],
    alertes: list[str],
    announced_by: Mapping[str, re.Pattern[str]],
) -> list[str]:
    """Scans only (#128): one « verdict illisible » alert per scalar verdict of ``resultat``
    left empty although the document announces it (its label is seen, « Étiquette énergie . @ »,
    « Sism: 1 Redon: 1 »). Nothing is guessed: the value stays empty, a reviewer reads it.

    ``announced_by``: scalar verdict -> OCR-tolerant pattern, on the folded text, of the
    label that announces it."""
    flat = fold(doc.flat)
    found: list[str] = []
    for name, announced in announced_by.items():
        if name not in resultat or resultat[name] is not None:
            continue
        if any(a.startswith(f"{UNREADABLE_VERDICT}resultat.{name}") for a in alertes):
            continue
        # The line that announces it, else (label cut by a line break) the folded text.
        line = next((ln for ln in doc.lines if announced.search(fold(ln))), None)
        m = announced.search(flat) if line is None else None
        if line is None and m is None:
            continue
        lu = (line if line is not None else flat[m.start() : m.start() + 60] if m else "").strip(
            " .:;|[]"
        )
        found.append(f"{UNREADABLE_VERDICT}resultat.{name} (lu « {lu} »)")
    return found


# --- Coded rows (issue #183) ------------------------------------------------------------
# Generic reader of the tables whose rows start with a code (« E03 | … », « L02 | … »): the
# real estate control points and risks, the invoice lines and the defects of the showcase
# domains. Same rules as the real estate reader (``domaines/immobilier/extraction.py``), with
# its domain-specific patterns turned into parameters: with the real estate patterns, these
# functions give the same results as its own (tested on its scan corpus).

#: Lines that are never a table row, in any domain: page markers and the demo footer.
NOT_A_ROW = re.compile(r"^(?:\[page|document fictif|legende)")
#: Pattern that never matches: default for an optional table start.
NEVER = re.compile(r"(?!)")


def strip_leader_noise(label: str) -> str | None:
    """OCR reads the dotted leader between a label and its value as a stray short token
    (« d'eau Le », « combustion c », « argiles .e »): drop trailing punctuation and
    1-2 letter lowercase fragments or a lone capital, never a real word."""
    tokens = label.split()
    while tokens and (
        PUNCT_ONLY.match(tokens[-1])
        or re.fullmatch(r"[\W_]*(?:[A-Za-zé]?[a-zé]|[A-Z])[\W_]*", tokens[-1])
    ):
        tokens.pop()
    return " ".join(tokens).strip(" .:|") or None


def clean_cell(cell: str | None) -> str | None:
    """A table cell without its border marks; None when it holds only punctuation."""
    if cell is None or PUNCT_ONLY.match(cell):
        return None
    return cell.strip(" .:;|[]") or None


def unread_alert(liste: str, cle: str, verdict: str, lu: str | None) -> str:
    """« verdict illisible » alert of the ``verdict`` of item ``cle`` of list ``liste``."""
    lu = (lu or "").strip(" .:;|[]")
    suffix = f" (lu « {lu} »)" if lu else ""
    return f"{UNREADABLE_VERDICT}resultat.{liste}[{cle}].{verdict}{suffix}"


def header_roles(
    line: str, roles: Mapping[str, str], first: str = "code", min_columns: int = 3
) -> list[str] | None:
    """Roles of the columns of a grid header (« Code | Désignation | Qté | Montant »), or None.

    ``roles``: folded header cell -> role. A header starts with the ``first`` role, has at
    least ``min_columns`` columns and only known cells."""
    found = [roles.get(fold(c)) for c in line.split("|")]
    if len(found) >= min_columns and found[0] == first and None not in found:
        return [r for r in found if r is not None]
    return None


@dataclass(frozen=True)
class CodedRow:
    """One grid row read: its line, its normalised code, its cells after the code and, when a
    header was read above it and the row fits it, the cells by role (border noise removed)."""

    index: int
    code: str
    cells: tuple[str, ...]
    line: str
    by_role: Mapping[str, str | None]

    def get(self, role: str) -> str | None:
        return self.by_role.get(role)


def read_coded_rows(
    lines: Sequence[str], letters: str, roles: Mapping[str, str] | None = None
) -> tuple[list[CodedRow], set[int]]:
    """Grid rows « CODE | cell | … » of ``lines`` (codes: one of ``letters`` + two digits,
    OCR-tolerant), and the indices of the lines used (headers and rows), to give to
    :func:`unread_coded_rows`. With ``roles`` (see :func:`header_roles`), a header line sets
    the role of each column for the rows below it."""
    rows: list[CodedRow] = []
    used: set[int] = set()
    columns: list[str] | None = None
    for i, line in enumerate(lines):
        if "|" not in line:
            continue
        header = header_roles(line, roles) if roles else None
        if header is not None:
            columns = header
            used.add(i)
            continue
        row = split_row(line, letters)
        if row is None:
            continue
        code, cells = row
        by_role: dict[str, str | None] = {}
        fitted = list(cells)
        if columns is not None:
            # A right border read by OCR adds empty cells (« … | 3 | | . »): not a column.
            while len(fitted) > len(columns) - 1 and clean_cell(fitted[-1]) is None:
                fitted.pop()
        if columns is not None and len(fitted) <= len(columns) - 1:
            padded = [*fitted, *[""] * (len(columns) - 1 - len(fitted))]
            by_role = {r: clean_cell(c) for r, c in zip(columns[1:], padded, strict=True)}
        rows.append(CodedRow(i, code, tuple(cells), line, by_role))
        used.add(i)
    return rows, used


def is_row_like(line: str, not_a_row: re.Pattern[str] = NOT_A_ROW) -> bool:
    """Enough real words to be a table row, not a speck line (« CT eee ee », « | . | »)."""
    return len(re.findall(r"[^\W\d_]{3,}", line)) >= 2 and not not_a_row.match(fold(line))


def is_coded_row(rest: str, verdict_word: re.Pattern[str] | None) -> bool:
    """After a readable code, at least one word of a label or a verdict word (« R04 roux de »)."""
    if re.search(r"[^\W\d_]{3,}", rest):
        return True
    return verdict_word is not None and verdict_word.search(rest) is not None


def _no_continuation(line: str) -> None:
    return None


def unread_coded_rows(
    lines: Sequence[str],
    used: set[int],
    prefix: str,
    known: set[str],
    verdict_word: re.Pattern[str] | None = None,
    ocr: bool = False,
    *,
    table_start: re.Pattern[str] = NEVER,
    not_a_row: re.Pattern[str] = NOT_A_ROW,
    continuation: Callable[[str], object | None] = _no_continuation,
) -> list[tuple[str | None, str, str]]:
    """Rows of a table that were seen but not read, as (code or None, rest of the row, line).

    - a row whose code is readable and not in ``known`` (``known`` is updated);
    - a row without a readable code that sits between two rows that were read, or right
      before the first / after the last one when it ends with a verdict word.
    ``used``: lines read as a header, a row or a row's continuation; ``prefix``: letters of
    the codes (empty for a table without codes).

    With ``ocr`` (scans: a row announced by the document is never lost without an alert): a
    code may follow any punctuation and carry a single word; rows without a code ending with
    a verdict word are looked for in the whole run of such lines above and below the rows
    read; rows between a table start missed by the header rules (``table_start``, on the
    folded line) and the first row read are rows of the table.

    Domain parameters: ``not_a_row`` (folded lines that are never a row), ``continuation``
    (not None for a line that continues the row above it, e.g. « Localisation : … »)."""
    if not used and ocr:
        # Nothing read: the table starts at its header, if OCR read one.
        head = next((i for i, ln in enumerate(lines) if table_start.match(fold(ln))), None)
        used = set() if head is None else {head}
    if not used:
        return []
    first, last = min(used), max(used)
    lead = r"(?:[^|]*\|)?[\W_]*" if ocr else r"[-–—=_\s]*"
    code_start = re.compile(
        rf"^{lead}(?P<code>[{prefix}]\s?[0-9oOIlS]{{2,3}})(?![\w'])"
        r"[\s|.:;\-–—]*(?P<rest>.*)$"
        if prefix
        else r"(?!)"
    )
    top = first - 1
    if top >= 1 and continuation(lines[top]) is not None:
        top -= 1
    damaged_code = re.compile(rf"^[\W_]*[{prefix}]\s?[0-9oOIlS]{{1,3}}(?![\w'])")

    def row_like(line: str) -> bool:
        return is_row_like(line, not_a_row)

    def edge_row(i: int) -> bool:
        line = lines[i]
        announced = verdict_word is not None and verdict_word.search(line) is not None
        if ocr and prefix and damaged_code.match(line):
            announced = True
        return i not in used and row_like(line) and continuation(line) is None and announced

    def coded_row(i: int) -> bool:
        m = code_start.match(lines[i])
        return (
            m is not None
            and normalize_code(m.group("code"), prefix) is not None
            and is_coded_row(m.group("rest"), verdict_word)
        )

    edges = {top, first - 1, last + 1}
    start = first
    if ocr:

        def in_run(i: int) -> bool:
            return i in used or coded_row(i) or edge_row(i)

        i = top
        while i >= 0 and in_run(i):
            edges.add(i)
            i -= 1
        i = last + 1
        while i < len(lines) and in_run(i):
            edges.add(i)
            i += 1
        start = next(
            (i for i in range(first - 1, -1, -1) if table_start.match(fold(lines[i]))),
            first,
        )
    found: list[tuple[str | None, str, str]] = []
    for i, line in enumerate(lines):
        if i in used or continuation(line) is not None:
            continue
        m = code_start.match(line)
        code = normalize_code(m.group("code"), prefix) if m else None
        if m and code:
            coded = (
                is_coded_row(m.group("rest"), verdict_word)
                if ocr
                else row_like(line) and i >= first
            )
            if coded and code not in known:
                known.add(code)
                found.append((code, m.group("rest"), line))
            if coded or not ocr:
                continue
        if not row_like(line):
            continue
        if first < i < last or start < i < first or (i in edges and edge_row(i)):
            found.append((None, line, line))
    return found


def split_unread_row(
    rest: str, roles: Sequence[str] | None, last_cell: bool = False, verdict_role: str = "resultat"
) -> tuple[str | None, str | None]:
    """(label, what was read in place of the verdict) of a row whose verdict is unreadable.
    The verdict is in the header's ``verdict_role`` column (``roles`` starts with the code's
    role), else the last cell (``last_cell``) or the second one."""
    if "|" in rest:
        cells = [c.strip() for c in rest.split("|")]
        cells = [c for c in cells if c and not PUNCT_ONLY.match(c)]
        if not cells:
            return None, None
        if roles is not None and verdict_role in roles[1:]:
            pos = list(roles[1:]).index(verdict_role)
            raw = [c.strip() for c in rest.split("|")]
            lu = raw[pos] if pos < len(raw) else None
            return strip_leader_noise(cells[0]), lu
        if len(cells) < 2:
            return strip_leader_noise(cells[0]), None
        return strip_leader_noise(cells[0]), cells[-1] if last_cell else cells[1]
    rest = rest.strip(" -–—")
    if " : " in rest:
        libelle, lu = rest.split(" : ", 1)
        return strip_leader_noise(libelle), lu
    return strip_leader_noise(rest), None
