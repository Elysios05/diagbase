"""HTTP API routers."""

from __future__ import annotations

from fastapi import FastAPI


def register_routes(app: FastAPI) -> None:
    from diagbase.api import auth, exploitation, health, rapports, requetes, revue

    for module in (health, auth, rapports, revue, requetes, exploitation):
        app.include_router(module.router)
