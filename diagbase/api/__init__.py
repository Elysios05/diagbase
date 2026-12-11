"""HTTP API routers."""

from __future__ import annotations

from fastapi import FastAPI


def register_routes(app: FastAPI) -> None:
    from diagbase.api import (
        aide,
        auth,
        diagnostiqueurs,
        exploitation,
        health,
        rapports,
        relecteur,
        requetes,
        revue,
        spa,
        tableau,
    )

    for module in (
        health,
        auth,
        aide,
        rapports,
        revue,
        relecteur,
        requetes,
        exploitation,
        diagnostiqueurs,
        tableau,
        spa,
    ):
        app.include_router(module.router)
