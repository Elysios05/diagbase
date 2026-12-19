"""Synthetic liasses (several diagnostics of one property in one PDF) built from the demo reports.

Used until the demo generator writes its own liasses (#102). Each liasse concatenates 2 to 5
reports of different types; some get a cover page, a contents page or an annex page (photos,
no title) after a report. The ground truth is the list of (type, first page, last page).
"""

from __future__ import annotations

import io
import json
import random
from dataclasses import dataclass
from pathlib import Path

from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

from diagbase.domaines.immobilier.demo.generator import generate
from diagbase.domaines.immobilier.demo.layouts import TITRES

Truth = tuple[str, int, int]


@dataclass
class Liasse:
    nom: str
    pdf: bytes
    verite: list[Truth]
    scans: int  # number of scanned reports inside


def _text_page(lines: list[str]) -> bytes:
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    y = 800.0
    for i, line in enumerate(lines):
        c.setFont("Helvetica-Bold" if i == 0 else "Helvetica", 14 if i == 0 else 10)
        c.drawString(60, y, line)
        y -= 24 if i == 0 else 16
    c.save()
    return buf.getvalue()


def _cover(adresse: str, types: list[str]) -> bytes:
    lines = ["Dossier de diagnostic technique", f"Bien : {adresse}", "Rapports joints :"]
    return _text_page([*lines, *(f"- {TITRES[t]}" for t in types), "Document fictif"])


def _contents(types: list[str]) -> bytes:
    lines = ["Sommaire"]
    lines += [f"{TITRES[t]} ........ page {i + 2}" for i, t in enumerate(types)]
    return _text_page([*lines, "Document fictif"])


def _annex(rng: random.Random) -> bytes:
    pieces = ["Séjour", "Cuisine", "Chambre 1", "Salle d'eau", "Cave", "Combles"]
    lines = ["Annexe - photographies"]
    lines += [f"Photo {i + 1} : {p}" for i, p in enumerate(rng.sample(pieces, 4))]
    return _text_page([*lines, "Document fictif - données synthétiques"])


def _concat(parts: list[bytes]) -> bytes:
    import pypdfium2 as pdfium

    out = pdfium.PdfDocument.new()
    for part in parts:
        src = pdfium.PdfDocument(part)
        out.import_pages(src)
        src.close()
    buf = io.BytesIO()
    out.save(buf)
    out.close()
    return buf.getvalue()


def build_liasses(
    work_dir: Path, n: int, seed: int, n_reports: int = 200, scans: bool = True
) -> list[Liasse]:
    """``n`` liasses made from ``n_reports`` demo reports generated with ``seed``.

    ``scans=False`` keeps text PDFs only (no tesseract needed to read them)."""
    generate(work_dir, n=n_reports, seed=seed)
    entries = json.loads((work_dir / "verite_terrain.json").read_text(encoding="utf-8"))
    by_type: dict[str, list[dict[str, object]]] = {}
    for e in entries:
        if scans or not e["scanne"]:
            by_type.setdefault(str(e["attendu"]["type_diagnostic"]), []).append(e)
    rng = random.Random(seed)
    liasses = []
    for k in range(n):
        types = rng.sample(sorted(by_type), rng.randint(2, min(5, len(by_type))))
        reports = [rng.choice(by_type[t]) for t in types]
        parts: list[bytes] = []
        roll = rng.random()
        if roll < 0.2:
            adresse = str(reports[0]["attendu"]["bien"]["adresse"])  # type: ignore[index]
            parts.append(_cover(adresse, types))
        elif roll < 0.35:
            parts.append(_contents(types))
        verite: list[Truth] = []
        for t, report in zip(types, reports, strict=True):
            first = len(parts) + 1
            parts.append((work_dir / "pdf" / str(report["fichier"])).read_bytes())
            if rng.random() < 0.15:
                parts.append(_annex(rng))
            verite.append((t, first, len(parts)))
        nb_scans = sum(bool(r["scanne"]) for r in reports)
        liasses.append(Liasse(f"liasse_{k + 1:03d}", _concat(parts), verite, nb_scans))
    return liasses
