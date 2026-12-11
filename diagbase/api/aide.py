"""User guide served by the application (issue #129).

The guide (``docs/guide-utilisateur.md``) is sent as plain UTF-8 Markdown; the ``/aide`` screen
renders it (#156). Its screenshots (``docs/captures/``) are served by ``/api/aide/images/…``.
"""

from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse, PlainTextResponse

from diagbase.auth import CurrentUser, publique

GUIDE = Path(__file__).resolve().parents[2] / "docs" / "guide-utilisateur.md"
# The guide links its screenshots as ``captures/…`` (relative to ``docs/``).
CAPTURES = GUIDE.parent / "captures"
IMAGES = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp"}

router = APIRouter(prefix="/api/aide", tags=["aide"])


@router.get("/guide-utilisateur", response_class=PlainTextResponse)
def guide_utilisateur(_u: CurrentUser = Depends(publique)) -> PlainTextResponse:
    """The user guide, as plain text (public: the guide describes every role)."""
    if not GUIDE.is_file():
        raise HTTPException(404, "Guide utilisateur introuvable.")
    return PlainTextResponse(GUIDE.read_text(encoding="utf-8"))


@router.get("/images/{chemin:path}", response_class=FileResponse)
def image_guide(chemin: str, _u: CurrentUser = Depends(publique)) -> FileResponse:
    """A screenshot of the guide; only image files under ``docs/captures/``."""
    racine = CAPTURES.resolve()
    fichier = (racine / chemin).resolve()
    if (
        not fichier.is_relative_to(racine)
        or fichier.suffix.lower() not in IMAGES
        or not fichier.is_file()
    ):
        raise HTTPException(404, "Image du guide introuvable.")
    return FileResponse(fichier, media_type=IMAGES[fichier.suffix.lower()])
