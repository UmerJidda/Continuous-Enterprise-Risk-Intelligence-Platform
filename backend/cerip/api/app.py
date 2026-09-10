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

from cerip.api.graph_router import router as graph_router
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
    app.include_router(graph_router)

    @app.on_event("startup")
    def on_startup() -> None:
        if os.environ.get("DATABASE_URL"):
            init_db()
        if os.environ.get("NEO4J_URI"):
            try:
                from cerip.graph.infrastructure.neo4j.neo4j_client import get_neo4j_driver
                from cerip.graph.infrastructure.neo4j.neo4j_repository import Neo4jGraphRepository
                Neo4jGraphRepository(get_neo4j_driver()).setup_constraints_and_indexes()
            except Exception as _exc:
                import logging
                logging.getLogger(__name__).warning("Neo4j startup init failed: %s", _exc)

    return app
