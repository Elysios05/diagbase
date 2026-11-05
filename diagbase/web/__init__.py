"""Server-rendered web interface (Jinja2 + HTMX)."""

from __future__ import annotations

from fastapi import FastAPI


def register_web(app: FastAPI) -> None:
    """Mount the web pages on ``app`` (filled in by the web UI step)."""
