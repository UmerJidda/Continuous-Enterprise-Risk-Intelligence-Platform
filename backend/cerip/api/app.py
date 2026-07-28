"""
Application factory.

Wires together FastAPI, Jinja2, static files, and all routers.
Call create_app() to get a configured ASGI application instance.
"""

from __future__ import annotations

import os
from pathlib import Path

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from cerip.api.health import router as health_router
from cerip.api.web import router as web_router
from cerip.persistence.database import init_db

BASE_DIR = Path(__file__).parent


def create_app() -> FastAPI:
    app = FastAPI(
        title="CERIP Explorer",
        description="Continuous Enterprise Risk Intelligence Platform",
        version="0.1.0",
        docs_url="/api/docs",
        redoc_url="/api/redoc",
    )

    app.mount(
        "/static",
        StaticFiles(directory=str(BASE_DIR / "static")),
        name="static",
    )

    app.include_router(health_router)
    app.include_router(web_router)

    @app.on_event("startup")
    def on_startup() -> None:
        if os.environ.get("DATABASE_URL"):
            init_db()

    return app
