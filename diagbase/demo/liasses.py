"""Synthetic bundles ("liasses"): several diagnostics of one property in a single PDF.

A bundle is what a technical diagnostic file looks like when it is delivered as one PDF: 2 to 5
different diagnostics of the same property, by the same firm, concatenated. Some bundles start
with a cover page, some also with a table of contents. The ground truth records, for each bundle,
which diagnostic sits on which pages, so that the splitting step can be measured.

Bundles are drawn from their own random stream, after the regular reports: asking for bundles
never changes the regular set (benchmark stays the same).
"""

from __future__ import annotations

import hashlib
import io
import random
import re
from dataclasses import dataclass, field
from datetime import timedelta
from typing import Any

import pypdfium2 as pdfium
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen.canvas import Canvas

from diagbase.demo.generator import (
    CABINETS,
    TYPES,
    DocSpec,
    Referentiel,
    _eligible,
    _random_date,
    _resultat,
    build_attendu,
    build_canonique,
    render_spec,
)
from diagbase.demo.layouts import FOOTER, TITRES

# How a bundle opens, in turn: nothing, a cover page, a cover page then a table of contents.
OUVERTURES = ("aucune", "garde", "garde_sommaire")


@dataclass
class LiasseSpec:
    fichier: str
    ouverture: str
    specs: list[DocSpec] = field(default_factory=list)


def plan_liasses(ref: Referentiel, n_liasses: int, seed: int) -> list[LiasseSpec]:
    """Plan ``n_liasses`` bundles. Every diagnostic is clean (no planted error, not scanned): the
    point of a bundle is the splitting, not the quality checks."""
    rng = random.Random(seed * 7919 + 5)
    liasses: list[LiasseSpec] = []
    for i in range(1, n_liasses + 1):
        bien = rng.choice(ref.biens)
        possibles = [t for t in TYPES if _eligible(bien, t)]
        k = rng.randint(2, min(5, len(possibles)))
        tires = set(rng.sample(possibles, k))
        types = [t for t in TYPES if t in tires]  # usual order of a file
        cab = rng.choices(CABINETS, weights=[c.poids for c in CABINETS])[0]
        op = rng.choice([o for o in ref.operateurs if o.cabinet is cab])
        visite = _random_date(rng)
        date_rapport = visite + timedelta(days=rng.randint(0, 12))
        prefixe = f"{cab.prefixe_dossier}-{visite.year % 100:02d}"
        liasse = LiasseSpec(fichier=f"liasse_{i:04d}.pdf", ouverture=OUVERTURES[i % 3])
        for j, type_diag in enumerate(types, start=1):
            liasse.specs.append(
                DocSpec(
                    cabinet=cab,
                    operateur=op,
                    bien=bien,
                    type_diag=type_diag,
                    date_visite=visite,
                    date_rapport=date_rapport,
                    resultat=_resultat(type_diag, rng, bien.surface),
                    dossier=f"{prefixe}-{9000 + i * 10 + j:04d}",
                    fichier=f"{liasse.fichier}#{j}",
                )
            )
        liasses.append(liasse)
    return liasses


def _page_pdf(lignes: list[tuple[str, int, str]]) -> bytes:
    """A one-page PDF of (font, size, text) lines, top to bottom."""
    buf = io.BytesIO()
    canvas = Canvas(buf, pagesize=A4, invariant=1)
    y = A4[1] - 90
    for font, size, text in lignes:
        canvas.setFont(font, size)
        canvas.drawString(60, y, text)
        y -= size + 12
    canvas.setFont("Helvetica", 7)
    canvas.drawString(40, 22, FOOTER)
    canvas.showPage()
    canvas.save()
    return buf.getvalue()


def _page_de_garde(liasse: LiasseSpec) -> bytes:
    first = liasse.specs[0]
    bien = first.bien
    return _page_pdf(
        [
            ("Helvetica-Bold", 20, "Dossier de diagnostic technique"),
            ("Helvetica", 12, f"{bien.adresse}, {bien.code_postal} {bien.ville}"),
            ("Helvetica", 12, first.cabinet.nom_ecrit),
            ("Helvetica", 12, f"Visite du {first.date_visite.strftime('%d/%m/%Y')}"),
            ("Helvetica", 10, f"{len(liasse.specs)} diagnostics réunis dans ce dossier"),
        ]
    )


def _sommaire(liasse: LiasseSpec, debuts: list[int]) -> bytes:
    lignes = [("Helvetica-Bold", 16, "Sommaire")]
    for spec, debut in zip(liasse.specs, debuts, strict=True):
        lignes.append(("Helvetica", 11, f"{TITRES[spec.type_diag]} ... page {debut}"))
    return _page_pdf(lignes)


def _nb_pages(pdf: bytes) -> int:
    doc = pdfium.PdfDocument(pdf)
    try:
        return len(doc)
    finally:
        doc.close()


# PDFium stamps the saved file with the current time and a random /ID. To keep the bytes
# reproducible, the date is fixed and the /ID becomes a hash of the content. Replacements have the
# same length, so the byte offsets of the PDF (xref table) stay valid.
_CREATION_DATE = re.compile(rb"(/CreationDate\(D:)\d{14}")
_ID = re.compile(rb"/ID\[<([0-9A-Fa-f]{32})><([0-9A-Fa-f]{32})>\]")


def _reproductible(pdf: bytes) -> bytes:
    pdf = _CREATION_DATE.sub(rb"\g<1>20000101000000", pdf)
    sans_id = _ID.sub(b"/ID[<" + b"0" * 32 + b"><" + b"0" * 32 + b">]", pdf)
    empreinte = hashlib.md5(sans_id, usedforsecurity=False).hexdigest().upper().encode()
    return _ID.sub(b"/ID[<" + empreinte + b"><" + empreinte + b">]", pdf)


def _concatener(parties: list[bytes]) -> bytes:
    dest = pdfium.PdfDocument.new()
    sources = [pdfium.PdfDocument(p) for p in parties]
    try:
        for src in sources:
            dest.import_pages(src)
        buf = io.BytesIO()
        dest.save(buf)
        return _reproductible(buf.getvalue())
    finally:
        for src in sources:
            src.close()
        dest.close()


def render_liasse(liasse: LiasseSpec, seed: int) -> tuple[bytes, dict[str, Any]]:
    """The bundle PDF and its ground-truth entry."""
    rendus: list[tuple[DocSpec, dict[str, Any], bytes]] = []
    for spec in liasse.specs:
        attendu = build_attendu(spec)
        rendus.append((spec, attendu, render_spec(spec, attendu, seed)))

    n_ouverture = {"aucune": 0, "garde": 1, "garde_sommaire": 2}[liasse.ouverture]
    page = n_ouverture + 1
    diagnostics: list[dict[str, Any]] = []
    for spec, attendu, pdf in rendus:
        fin = page + _nb_pages(pdf) - 1
        diagnostics.append(
            {
                "type_diagnostic": spec.type_diag,
                "page_debut": page,
                "page_fin": fin,
                "attendu": attendu,
                "canonique": build_canonique(spec),
            }
        )
        page = fin + 1

    parties: list[bytes] = []
    if n_ouverture >= 1:
        parties.append(_page_de_garde(liasse))
    if n_ouverture == 2:
        parties.append(_sommaire(liasse, [d["page_debut"] for d in diagnostics]))
    parties += [pdf for _, _, pdf in rendus]
    entry = {
        "fichier": liasse.fichier,
        "cabinet": liasse.specs[0].cabinet.raison_sociale,
        "ref_bien": liasse.specs[0].bien.ref,
        "nb_pages": page - 1,
        "page_de_garde": 1 if n_ouverture >= 1 else None,
        "sommaire": 2 if n_ouverture == 2 else None,
        "diagnostics": diagnostics,
    }
    return _concatener(parties), entry
