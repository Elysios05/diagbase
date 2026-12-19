"""Compare the readings of scanned pages (tesseract, Docling, the better of both) — issue #108.

Usage : python -m diagbase.extraction.mesure_lecture [--n 200] [--seed 42] [--max 20]
            [--lectures tesseract,docling,meilleure] [--degrades] [--travail var/mesure_lecture]

On the scans of a generated set (the benchmark's: ``--n 200 --seed 42``, 20 scans) and, with
``--degrades``, on harder copies of them (:func:`degrade_scan`: stronger rotation, heavy noise,
low resolution), each reading is measured with the mock extraction: exact fields (benchmark
rule), wrong verdicts (:mod:`diagbase.extraction.verdicts`), seconds per page and share of the
values located on the page (#103). The report goes to ``--travail``, never to ``docs/``.
"""

from __future__ import annotations

import argparse
import io
import json
import os
import random
import shutil
import time
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw, ImageFilter
from reportlab.lib.pagesizes import A4
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen.canvas import Canvas

from diagbase.pdfium_verrou import PDFIUM

DEGRADATIONS = ("rotation", "bruit", "basse résolution")
UNKNOWN_TYPE = "type de diagnostic non reconnu"  # alert of a document without a type
RENDER_DPI = 300
LOW_DPI = 120


def degrade_image(image: Image.Image, kind: str, rng: random.Random) -> Image.Image:
    """A harder scan of a grey page image rendered at :data:`RENDER_DPI` (deterministic for a
    given ``rng`` state). ``rotation``: 2 to 3.5 degrees; ``bruit``: blur and dense speckles;
    ``basse résolution``: resampled at :data:`LOW_DPI` dpi (and back, the PDF page size is
    unchanged)."""
    img = image.convert("L")
    if kind == "rotation":
        angle = rng.choice((-1, 1)) * rng.uniform(2.0, 3.5)
        return img.rotate(angle, resample=Image.Resampling.BICUBIC, fillcolor=246)
    if kind == "bruit":
        img = img.filter(ImageFilter.GaussianBlur(0.8))
        draw = ImageDraw.Draw(img)
        w, h = img.size
        for _ in range(12000):
            x, y = rng.randrange(w), rng.randrange(h)
            grey = rng.randrange(60, 200)
            size = rng.choice((0, 0, 1, 2))
            draw.ellipse((x, y, x + size, y + size), fill=grey)
        return img
    if kind == "basse résolution":
        w, h = img.size
        small = img.resize(
            (w * LOW_DPI // RENDER_DPI, h * LOW_DPI // RENDER_DPI), Image.Resampling.BILINEAR
        )
        return small.resize((w, h), Image.Resampling.NEAREST)
    raise ValueError(f"unknown degradation: {kind}")


def degrade_scan(source: Path, target: Path, kind: str, rng: random.Random) -> int:
    """Write ``target``, an image-only PDF of the pages of ``source`` degraded by ``kind``.
    Returns the number of pages."""
    import pypdfium2 as pdfium

    images: list[Image.Image] = []
    with PDFIUM:
        pdf = pdfium.PdfDocument(str(source))
        try:
            for i in range(len(pdf)):
                page = pdf[i]
                images.append(page.render(scale=RENDER_DPI / 72, grayscale=True).to_pil().copy())
                page.close()
        finally:
            pdf.close()
    out = io.BytesIO()
    canvas = Canvas(out, pagesize=A4, invariant=1)
    for image in images:
        img = degrade_image(image, kind, rng)
        canvas.drawImage(ImageReader(img), 0, 0, width=A4[0], height=A4[1])
        canvas.showPage()
    canvas.save()
    target.write_bytes(out.getvalue())
    return len(images)


@contextmanager
def scan_reading_env(reading: str) -> Iterator[None]:
    """``DIAGBASE_LECTURE_SCAN`` set to ``reading`` for the block, restored after."""
    before = os.environ.get("DIAGBASE_LECTURE_SCAN")
    os.environ["DIAGBASE_LECTURE_SCAN"] = reading
    try:
        yield
    finally:
        if before is None:
            del os.environ["DIAGBASE_LECTURE_SCAN"]
        else:
            os.environ["DIAGBASE_LECTURE_SCAN"] = before


@dataclass
class ReadingResult:
    """Figures of one reading on one set of scans."""

    lecture: str
    documents: int = 0
    pages: int = 0
    secondes: float = 0.0  # reading time only (text and OCR), not the extraction
    champs: int = 0
    champs_exacts: int = 0
    verdicts_faux: list[str] = field(default_factory=list)
    # Verdicts left empty with a « verdict illisible » alert: the report goes to review (#123).
    verdicts_en_revue: int = 0
    # Expected verdicts missing from the output with no « verdict illisible » alert that
    # covers them: the report would not go to review for that verdict (#126).
    verdicts_muets: list[str] = field(default_factory=list)
    valeurs: int = 0  # values of the outputs that should be located
    valeurs_localisees: int = 0
    lectures_retenues: dict[str, int] = field(default_factory=dict)  # pages by reading kept
    premier_chargement: float | None = None  # Docling: building the converter (models)
    erreur: str | None = None  # reading not measured, and why

    @property
    def pct_champs(self) -> float:
        return 100 * self.champs_exacts / max(self.champs, 1)

    @property
    def s_par_page(self) -> float:
        return self.secondes / max(self.pages, 1)

    @property
    def pct_localisees(self) -> float:
        return 100 * self.valeurs_localisees / max(self.valeurs, 1)


def measure(
    pdf_dir: Path, entries: list[dict[str, Any]], reading: str, work: Path, lang: str = "fra"
) -> ReadingResult:
    """Read and extract every document of ``entries`` (ground truth entries whose ``fichier``
    is in ``pdf_dir``) with ``reading``. Each reading works on its own copy of the files, so
    that no cached text of another reading is used."""
    from diagbase.benchmark import compare
    from diagbase.config import Settings
    from diagbase.extraction import lecture_docling
    from diagbase.extraction.champs import StructureError, loads_tolerant
    from diagbase.extraction.lecture_mock import UNREADABLE_VERDICT
    from diagbase.extraction.localisation import values_to_locate
    from diagbase.extraction.service import cached_text, run_extraction
    from diagbase.extraction.verdicts import VerdictTally, audit_verdicts

    res = ReadingResult(reading)
    if reading != "tesseract":
        if not lecture_docling.docling_available():
            res.erreur = "Docling non installé (extra .[layout])"
            return res
        start = time.perf_counter()
        try:
            lecture_docling._converter(lang)
        except Exception as exc:  # models not downloadable, broken install
            res.erreur = f"Docling inutilisable : {exc}"
            return res
        res.premier_chargement = time.perf_counter() - start
    copy_dir = work / reading.replace(" ", "_")
    if copy_dir.exists():
        shutil.rmtree(copy_dir)
    copy_dir.mkdir(parents=True)
    settings = Settings(ai_provider="mock", data_dir=work / "var", ocr_lang=lang)
    tally = VerdictTally()
    from diagbase.extraction.pdftext import readings_used

    before = readings_used.copy()
    with scan_reading_env(reading):
        for e in entries:
            path = copy_dir / e["fichier"]
            shutil.copy(pdf_dir / e["fichier"], path)
            start = time.perf_counter()
            pdf = cached_text(path, settings)  # the timed reading; the extraction re-uses it
            res.secondes += time.perf_counter() - start
            res.pages += pdf.nb_pages
            res.documents += 1
            out = run_extraction(path, settings)
            try:
                payload = loads_tolerant(out.sortie_brute)
            except StructureError:
                payload = {}
            payload = payload if isinstance(payload, dict) else {}
            before_vides = len(tally.vides)
            audit_verdicts(e["fichier"], e["attendu"], payload, tally)
            alertes = [str(a) for a in payload.get("alertes") or []]
            res.verdicts_en_revue += sum(1 for a in alertes if a.startswith(UNREADABLE_VERDICT))
            if UNKNOWN_TYPE not in alertes:  # no type: the whole report goes to review
                res.verdicts_muets += silent_misses(tally.vides[before_vides:], alertes)
            for _path, good in compare(e["attendu"], payload):
                res.champs += 1
                res.champs_exacts += good
            located = values_to_locate(payload)
            res.valeurs += len(located)
            res.valeurs_localisees += sum(1 for k in located if (out.positions or {}).get(k))
    res.verdicts_faux = [f"{w.nature} : {w}" for w in tally.faux]
    res.lectures_retenues = dict(readings_used - before)
    return res


def silent_misses(vides: list[str], alertes: list[str]) -> list[str]:
    """The empty verdicts of ``vides`` (« fichier resultat.liste[clé]… » of
    :class:`~diagbase.extraction.verdicts.VerdictTally`) that no « verdict illisible » alert
    covers: an alert on the same field, on the same list item, or on an unreadable row of the
    same list (« resultat.risques[illisible] »)."""
    from diagbase.extraction.lecture_mock import UNREADABLE_KEY, UNREADABLE_VERDICT

    unread = [a[len(UNREADABLE_VERDICT) :] for a in alertes if a.startswith(UNREADABLE_VERDICT)]
    silent: list[str] = []
    for vide in vides:
        path = vide.split(" ", 1)[1].removesuffix(" (non lu)")
        liste, _, rest = path.partition("[")
        item = f"{liste}[{rest.split(']', 1)[0]}]" if rest else path
        covered = any(
            a.startswith(item) or (rest and a.startswith(f"{liste}[{UNREADABLE_KEY}]"))
            for a in unread
        )
        if not covered:
            silent.append(vide)
    return silent


def to_markdown(results: dict[str, list[ReadingResult]]) -> str:
    """One table per document set."""
    lines: list[str] = []
    for name, rows in results.items():
        lines += [
            f"### {name}",
            "",
            "| Lecture | Documents (pages) | Champs exacts | Verdicts faux | Verdicts en revue "
            "| Verdicts manquants sans alerte | s / page | Valeurs localisées | Pages lues par "
            "| 1er chargement |",
            "|---|---|---|---|---|---|---|---|---|---|",
        ]
        for r in rows:
            if r.erreur:
                lines.append(f"| {r.lecture} | non mesurée : {r.erreur} | | | | | | | | |")
                continue
            first = f"{r.premier_chargement:.1f} s" if r.premier_chargement is not None else "—"
            used = ", ".join(f"{k} {v}" for k, v in sorted(r.lectures_retenues.items())) or "—"
            lines.append(
                f"| {r.lecture} | {r.documents} ({r.pages}) "
                f"| {r.champs_exacts}/{r.champs} ({r.pct_champs:.1f} %) "
                f"| {len(r.verdicts_faux)} | {r.verdicts_en_revue} "
                f"| {len(r.verdicts_muets)} | {r.s_par_page:.1f} "
                f"| {r.valeurs_localisees}/{r.valeurs} ({r.pct_localisees:.0f} %) | {used} "
                f"| {first} |"
            )
        faux = [(r.lecture, f) for r in rows for f in r.verdicts_faux]
        if faux:
            lines += ["", *(f"- {lecture} — {f}" for lecture, f in faux)]
        muets = [(r.lecture, m) for r in rows for m in r.verdicts_muets]
        if muets:
            lines += ["", *(f"- {lecture} — sans alerte : {m}" for lecture, m in muets)]
        lines.append("")
    return "\n".join(lines)


def degraded_set(
    pdf_dir: Path, entries: list[dict[str, Any]], target: Path, seed: int
) -> list[dict[str, Any]]:
    """Degraded copies of the scans of ``entries`` in ``target`` (the kinds of
    :data:`DEGRADATIONS` in turn); their ground truth entries, ``degradation`` added."""
    target.mkdir(parents=True, exist_ok=True)
    rng = random.Random(seed)
    out: list[dict[str, Any]] = []
    for i, e in enumerate(entries):
        kind = DEGRADATIONS[i % len(DEGRADATIONS)]
        degrade_scan(pdf_dir / e["fichier"], target / e["fichier"], kind, rng)
        out.append({**e, "degradation": kind})
    return out


def measure_damaged_scans(
    pdf_dir: Path, verite: list[dict[str, Any]], work: Path, seed: int, max_scans: int = 20
) -> dict[str, ReadingResult]:
    """Tesseract reading of the damaged copies (:func:`degraded_set`) of the first
    ``max_scans`` scans of ``verite``, one result per kind of :data:`DEGRADATIONS` (the
    benchmark's « scans abîmés » section, issue #123)."""
    scans = [e for e in verite if e.get("scanne")][:max_scans]
    degraded = degraded_set(pdf_dir, scans, work / "pdf_abimes", seed)
    return {
        kind: measure(
            work / "pdf_abimes",
            [e for e in degraded if e["degradation"] == kind],
            "tesseract",
            work / "lectures" / kind.replace(" ", "_"),
        )
        for kind in DEGRADATIONS
    }


def main() -> None:  # pragma: no cover - command line wrapper, measured by hand
    from diagbase.domaines.immobilier.demo.generator import generate

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--n", type=int, default=200)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--max", type=int, default=20, help="scans mesurés (défaut : 20)")
    parser.add_argument("--lectures", default="tesseract,docling,meilleure")
    parser.add_argument("--degrades", action="store_true", help="mesurer aussi les scans dégradés")
    parser.add_argument("--degrades-seuls", action="store_true")
    parser.add_argument("--travail", type=Path, default=Path("var") / "mesure_lecture")
    args = parser.parse_args()
    work = args.travail / f"seed{args.seed}-n{args.n}"
    if not (work / "verite_terrain.json").exists():
        generate(work, n=args.n, seed=args.seed)
    verite = json.loads((work / "verite_terrain.json").read_text(encoding="utf-8"))
    scans = [e for e in verite if e["scanne"]][: args.max]
    sets: dict[str, tuple[Path, list[dict[str, Any]]]] = {}
    if not args.degrades_seuls:
        sets[f"Scans du benchmark (graine {args.seed})"] = (work / "pdf", scans)
    if args.degrades or args.degrades_seuls:
        degraded = degraded_set(work / "pdf", scans, work / "pdf_degrades", args.seed)
        for kind in DEGRADATIONS:
            sets[f"Scans dégradés : {kind}"] = (
                work / "pdf_degrades",
                [e for e in degraded if e["degradation"] == kind],
            )
    results: dict[str, list[ReadingResult]] = {}
    for name, (pdf_dir, entries) in sets.items():
        for reading in args.lectures.split(","):
            print(f"{name} — {reading}…", flush=True)
            r = measure(pdf_dir, entries, reading.strip(), work / "lectures" / name)
            results.setdefault(name, []).append(r)
    report = to_markdown(results)
    (work / "rapport.md").write_text(report, encoding="utf-8")
    print(report)


if __name__ == "__main__":  # pragma: no cover
    main()
