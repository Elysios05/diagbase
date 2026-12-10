"""Pages of a PDF report as images, and where each extracted value sits on them (#105).

The browser shows a page as a PNG rendered here by ``pypdfium2`` (no PDF library in the web
app) and draws a frame over the zone of each value. Zones are in PDF points, origin at the top
left, pages numbered from 1 (``Rapport.positions``, #102/#103); the web app scales them to the
image. The confidence of each field (#104) is computed on demand by the quality module.
"""

from __future__ import annotations

import importlib
import io
import re
from pathlib import Path
from typing import Any, Literal

import pypdfium2 as pdfium
from pydantic import BaseModel
from sqlalchemy.orm import Session

from diagbase import models as m
from diagbase.quality.aliases import get_path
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


def nb_pages(path: Path) -> int | None:
    """Number of pages of a stored PDF, or None if it cannot be opened."""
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
    pdf = pdfium.PdfDocument(path)
    try:
        if not 1 <= numero <= len(pdf):
            return None
        page = pdf[numero - 1]
        try:
            bitmap = page.render(scale=largeur / page.get_width())
            image = bitmap.to_pil()
        finally:
            page.close()
    finally:
        pdf.close()
    buf = io.BytesIO()
    image.save(buf, format="PNG", optimize=True)
    return buf.getvalue()


def _positions_brutes(r: m.Rapport) -> Any:
    # ``Rapport.positions`` arrives with #102: read it softly until then.
    return getattr(r, "positions", None)


def positions_de(r: m.Rapport) -> dict[str, list[Zone]]:
    """Zones of every located value; empty for a Word document or before extraction."""
    brut = _positions_brutes(r)
    if not isinstance(brut, dict):
        return {}
    return {str(champ): [Zone.model_validate(z) for z in zones] for champ, zones in brut.items()}


_INDEXED = re.compile(r"^(?P<liste>[\w.]+)\[(?P<cle>[^\]]*)\]\.(?P<reste>[\w.]+)$")


def valeur_chemin(payload: dict[str, Any] | None, path: str) -> Any:
    """Value at a benchmark path: ``bien.adresse``, ``resultat.points_controle[2].resultat``
    (item index) or ``resultat.points_controle[E01].resultat`` (item key)."""
    if not payload:
        return None
    mo = _INDEXED.match(path)
    if mo is None:
        return get_path(payload, path)
    items = get_path(payload, mo["liste"])
    if not isinstance(items, list):
        return None
    cle = mo["cle"]
    item: Any = None
    if cle.isdigit():
        item = items[int(cle)] if int(cle) < len(items) else None
    else:
        champ_cle = CLES_LISTES.get(mo["liste"].rsplit(".", 1)[-1])
        item = next(
            (
                i
                for i in items
                if isinstance(i, dict) and champ_cle and str(i.get(champ_cle)) == cle
            ),
            None,
        )
    return get_path(item, mo["reste"]) if isinstance(item, dict) else None


def _majuscule(texte: str) -> str:
    return texte[:1].upper() + texte[1:]


def _module_confiance() -> Any:
    """``diagbase.quality.confiance`` (#104), or None while it is not delivered."""
    try:
        return importlib.import_module("diagbase.quality.confiance")
    except ModuleNotFoundError:
        return None


def confiances_de(session: Session, r: m.Rapport) -> dict[str, ConfianceChamp]:
    """Confidence of each non-null field (#104); empty for a report not yet extracted."""
    module = _module_confiance()
    if module is None or r.json_extrait is None:
        return {}
    resultat: dict[str, Any] = module.confiance_par_champ(session, r)
    return {
        champ: ConfianceChamp(
            niveau=c.niveau,
            raisons=list(c.raisons),
            libelle=_majuscule(libelle_champ(champ)),
            valeur=valeur_chemin(r.json_extrait, champ),
        )
        for champ, c in resultat.items()
    }
