"""FastAPI application factory."""

from __future__ import annotations

import logging
import threading
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from diagbase import __version__
from diagbase.config import get_settings
from diagbase.quality.engine import check_weights

log = logging.getLogger(__name__)


def _embedded_worker(stop: threading.Event) -> None:
    from diagbase.db import session_factory
    from diagbase.pipeline.depot import scan_inbox
    from diagbase.pipeline.workers import run_once

    settings = get_settings()
    sf = session_factory()
    while not stop.is_set():
        try:
            scan_inbox(sf, settings)
            if run_once(sf, settings).total:
                continue
        except Exception:  # keep the loop alive; errors are journaled per report
            log.exception("embedded worker iteration failed")
        stop.wait(settings.worker_poll_s)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    check_weights()  # quality weights must total 100: refuse to start otherwise
    stop = threading.Event()
    thread = None
    if get_settings().embedded_worker:
        thread = threading.Thread(target=_embedded_worker, args=(stop,), daemon=True)
        thread.start()
    yield
    stop.set()
    if thread:
        thread.join(timeout=5)


def create_app() -> FastAPI:
    check_weights()
    app = FastAPI(title="DiagBase", version=__version__, lifespan=lifespan)
    from diagbase.api import register_routes

    register_routes(app)
    try:
        from diagbase.web import register_web
    except ImportError:  # pragma: no cover - web UI not installed
        pass
    else:
        register_web(app)
    return app


app = create_app()
