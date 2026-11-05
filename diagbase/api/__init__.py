"""HTTP API routers."""

from __future__ import annotations

from fastapi import FastAPI


def register_routes(app: FastAPI) -> None:
    from diagbase.api import auth, exploitation, health, rapports, revue

    for module in (health, auth, rapports, revue, exploitation):
        app.include_router(module.router)
