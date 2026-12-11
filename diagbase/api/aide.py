"""User guide served by the application (issue #129).

The help panel of every screen ends with « Cette aide ne répond pas à votre question ? ». Until the
assistant arrives (#133), that link opens the user guide (``docs/guide-utilisateur.md``), sent as
plain UTF-8 text: readable in any browser, no Markdown renderer needed.
"""

from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import PlainTextResponse

from diagbase.auth import CurrentUser, publique

GUIDE = Path(__file__).resolve().parents[2] / "docs" / "guide-utilisateur.md"

router = APIRouter(prefix="/api/aide", tags=["aide"])


@router.get("/guide-utilisateur", response_class=PlainTextResponse)
def guide_utilisateur(_u: CurrentUser = Depends(publique)) -> PlainTextResponse:
    """The user guide, as plain text (public: the guide describes every role)."""
    if not GUIDE.is_file():
        raise HTTPException(404, "Guide utilisateur introuvable.")
    return PlainTextResponse(GUIDE.read_text(encoding="utf-8"))
