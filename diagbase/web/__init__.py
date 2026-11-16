"""Server-rendered web interface (Jinja2 + HTMX)."""

from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import HTTPException
from fastapi.responses import JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException

STATIC_DIR = Path(__file__).parent / "static"


def register_web(app: FastAPI) -> None:
    """Mount the web pages on ``app``."""
    from diagbase.web.pages import router
    from diagbase.web.templating import TEMPLATES

    app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
    app.include_router(router)

    @app.exception_handler(StarletteHTTPException)
    async def html_errors(request: Request, exc: HTTPException) -> Response:
        if request.url.path.startswith(
            ("/api", "/static")
        ) or "text/html" not in request.headers.get("accept", ""):
            return JSONResponse(
                {"detail": exc.detail},
                status_code=exc.status_code,
                headers=getattr(exc, "headers", None),
            )
        if exc.status_code == 403 and "diagbase_session" not in request.cookies:
            return RedirectResponse(
                "/connexion?erreur=Connectez-vous+pour+accéder+à+cette+page.", status_code=303
            )
        from diagbase.auth import ANONYMOUS

        return TEMPLATES.TemplateResponse(
            request,
            "erreur.html",
            {
                "request": request,
                "user": ANONYMOUS,
                "code": exc.status_code,
                "message": exc.detail,
                "is_relecteur": False,
                "is_admin": False,
                "info": None,
                "erreur": None,
            },
            status_code=exc.status_code,
        )
