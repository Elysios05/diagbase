"""HTTP API routers."""

from __future__ import annotations

from fastapi import FastAPI


def register_routes(app: FastAPI) -> None:
    from diagbase.api import auth, exploitation, health, rapports, requetes, revue, spa, tableau

    for module in (health, auth, rapports, revue, requetes, exploitation, tableau, spa):
        app.include_router(module.router)
