"""Serve the React interface built in ``web/dist`` under ``/app/``.

The React app is a single-page application: the browser asks for ``/app/suivi`` and React
Router picks the screen. So any path that is not a real file returns ``index.html``.
The React app is the only interface (the HTMX pages were removed, issue #26): ``/`` leads to it.
"""

from __future__ import annotations

import os
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse, RedirectResponse

from diagbase.auth import CurrentUser, publique

PREFIX = "/app"
DEFAULT_DIST = Path(__file__).resolve().parents[2] / "web" / "dist"

router = APIRouter(tags=["interface"], include_in_schema=False)


def dist_dir() -> Path:
    """Build folder, overridable with ``DIAGBASE_WEB_DIST`` (tests, Docker image)."""
    return Path(os.environ.get("DIAGBASE_WEB_DIST") or DEFAULT_DIST)


def _resolve(path: str) -> Path:
    root = dist_dir().resolve()
    index = root / "index.html"
    if not index.is_file():
        raise HTTPException(
            404, "Interface React non construite : lancez « cd web && npm run build »."
        )
    candidate = (root / path).resolve()
    # Never serve anything outside the build folder (../ in the path).
    if path and candidate.is_relative_to(root) and candidate.is_file():
        return candidate
    return index


@router.get(PREFIX, include_in_schema=False)
@router.get(PREFIX + "/{path:path}", include_in_schema=False)
def react_app(path: str = "", _u: CurrentUser = Depends(publique)) -> FileResponse:
    target = _resolve(path)
    # index.html must not be cached (it names the hashed assets of the current build).
    headers = {"Cache-Control": "no-cache"} if target.name == "index.html" else None
    return FileResponse(target, headers=headers)


@router.get("/", include_in_schema=False)
def home(_u: CurrentUser = Depends(publique)) -> RedirectResponse:
    """The site root opens the React app (its own home page is the dashboard)."""
    return RedirectResponse(PREFIX + "/")
