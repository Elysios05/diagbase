"""FastAPI application factory."""

from __future__ import annotations

from fastapi import FastAPI

from diagbase import __version__


def create_app() -> FastAPI:
    app = FastAPI(title="DiagBase", version=__version__)
    from diagbase.api import register_routes

    register_routes(app)
    return app


app = create_app()
