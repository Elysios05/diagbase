"""Pages of a PDF report as images, and where each extracted value sits on them (#105).

The browser shows a page as a PNG rendered here by ``pypdfium2`` (no PDF library in the web
app) and draws a frame over the zone of each value. Zones are in PDF points, origin at the top
left, pages numbered from 1 (``Rapport.positions``, #102/#103); the web app scales them to the
image. The confidence of each field (#104) is computed on demand by ``quality.confiance``.
"""

from __future__ import annotations

import io
import math
import re
from pathlib import Path
from typing import Any, Literal

import pypdfium2 as pdfium
from pydantic import BaseModel
from sqlalchemy.orm import Session

from diagbase import models as m
from diagbase.pdfium_verrou import PDFIUM
from diagbase.quality.aliases import get_path
from diagbase.quality.confiance import champs_valeurs, confiance_par_champ
from diagbase.quality.libelles import libelle_champ
from diagbase.quality.verdicts import CLES_LISTES

# Width of the rendered image, in pixels: the default fits the review pane on a large screen
# (twice its CSS width, for sharp text on a high-density display); the cap bounds the work.
LARGEUR_DEFAUT = 1000
LARGEUR_MIN = 200
LARGEUR_MAX = 2000

NiveauConfiance = Literal["douteuse", "a_verifier", "sure"]


class Zone(BaseModel):
    """Where a value is written: a box on one page, in PDF points (origin top left)."""

    page: int  # from 1
    x0: float
    top: float
    x1: float
    bottom: float
    largeur_page: float
    hauteur_page: float


class ConfianceChamp(BaseModel):
    """Confidence of one extracted field, with what the review list shows next to it."""

    niveau: NiveauConfiance
    raisons: list[str]  # in French, for the reviewer
    libelle: str  # readable label of the field path
    valeur: Any  # the extracted value at that path (None if it cannot be read back)


MAX_PIXELS = 40_000_000  # of one page image (an A4 page 1600 px wide has 3.6 million)


def nb_pages(path: Path) -> int | None:
    """Number of pages of a stored PDF, or None if it cannot be opened."""
    with PDFIUM:
        try:
            pdf = pdfium.PdfDocument(path)
        except (pdfium.PdfiumError, OSError):
            return None
        try:
            return len(pdf)
        finally:
            pdf.close()


def rendre_page(path: Path, numero: int, largeur: int) -> bytes | None:
    """PNG of page ``numero`` (from 1), ``largeur`` pixels wide; None if there is no such page."""
    with PDFIUM:
        pdf = pdfium.PdfDocument(path)
        try:
            if not 1 <= numero <= len(pdf):
                return None
            page = pdf[numero - 1]
            try:
                largeur_pt, hauteur_pt = page.get_size()
                # A very tall page is drawn narrower rather than filling the memory.
                echelle = min(
                    largeur / largeur_pt, math.sqrt(MAX_PIXELS / (largeur_pt * hauteur_pt))
                )
                bitmap = page.render(scale=echelle)
                image = bitmap.to_pil().copy()
            finally:
                page.close()
        finally:
            pdf.close()
    buf = io.BytesIO()
    image.save(buf, format="PNG", optimize=True)
    return buf.getvalue()


def positions_de(r: m.Rapport) -> dict[str, list[Zone]] | None:
    """Zones of every located value; None when the values were not located (Word document,
    before extraction, or extracted before #103): "not found" then means nothing."""
    if r.positions is None:
        return None
    return {champ: [Zone.model_validate(z) for z in zones] for champ, zones in r.positions.items()}


_INDEXED = re.compile(r"^(?P<liste>[\w.]+)\[(?P<index>\d+)\](?P<reste>.*)$")


def libelle(payload: dict[str, Any], path: str) -> str:
    """Readable label of a field path, first letter in capitals.

    An item of a result list is named by its key when the list has one
    (``resultat.points_controle[2].resultat`` -> "Résultat du point de contrôle E03"),
    otherwise by its rank (``… n° 3``).
    """
    mo = _INDEXED.match(path)
    texte = libelle_champ(path)
    if mo:
        items = get_path(payload, mo["liste"])
        index = int(mo["index"])
        item = items[index] if isinstance(items, list) and index < len(items) else None
        cle = CLES_LISTES.get(mo["liste"].rsplit(".", 1)[-1])
        if isinstance(item, dict) and cle and item.get(cle) not in (None, ""):
            texte = libelle_champ(f"{mo['liste']}[{item[cle]}]{mo['reste']}")
        if texte == path or texte.startswith(f"{mo['liste']}["):
            liste = mo["liste"].rsplit(".", 1)[-1].replace("_", " ")
            reste = mo["reste"].lstrip(".").replace("_", " ")
            texte = f"{liste} n° {index + 1}" + (f" : {reste}" if reste else "")
    elif texte == path:
        texte = path.rsplit(".", 1)[-1].replace("_", " ")
    return texte[:1].upper() + texte[1:]


def confiances_de(session: Session, r: m.Rapport) -> dict[str, ConfianceChamp]:
    """Confidence of each non-null field (#104); empty for a report not yet extracted."""
    if r.json_extrait is None:
        return {}
    valeurs = champs_valeurs(r.json_extrait)
    return {
        champ: ConfianceChamp(
            niveau=c.niveau,
            raisons=list(c.raisons),
            libelle=libelle(r.json_extrait, champ),
            valeur=valeurs.get(champ),
        )
        for champ, c in confiance_par_champ(session, r).items()
    }
