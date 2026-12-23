"""HTTP API routers."""

from __future__ import annotations

from fastapi import FastAPI


def register_routes(app: FastAPI) -> None:
    from diagbase.api import (
        aide,
        assistant,
        auth,
        diagnostiqueurs,
        domaines,
        exploitation,
        health,
        rapports,
        references,
        relecteur,
        requetes,
        revue,
        spa,
        tableau,
        webhooks,
    )

    for module in (
        health,
        auth,
        aide,
        domaines,
        rapports,
        revue,
        relecteur,
        requetes,
        assistant,
        exploitation,
        references,
        diagnostiqueurs,
        tableau,
        webhooks,
        spa,
    ):
        app.include_router(module.router)
