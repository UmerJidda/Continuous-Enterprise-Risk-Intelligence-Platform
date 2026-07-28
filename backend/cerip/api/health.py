"""
Health check endpoints.

GET /health/live   — liveness probe: returns 200 as long as the process is up.
GET /health/ready  — readiness probe: checks PostgreSQL connectivity and that
                     InventoryService can be constructed. Returns 503 if any
                     dependency is unavailable.

Used by Docker Compose healthcheck, and forward-compatible with Kubernetes
liveness/readiness probes.
"""

from __future__ import annotations

from fastapi import APIRouter
from fastapi.responses import JSONResponse

router = APIRouter(prefix="/health", tags=["health"])


@router.get("/live")
def liveness() -> dict:
    return {"status": "alive"}


@router.get("/ready")
def readiness() -> JSONResponse:
    checks: dict[str, str] = {}
    healthy = True

    # ── PostgreSQL connectivity ───────────────────────────────────────────────
    try:
        from cerip.persistence.database import get_engine
        engine = get_engine()
        with engine.connect() as conn:
            conn.execute(__import__("sqlalchemy").text("SELECT 1"))
        checks["postgres"] = "ok"
    except Exception as exc:
        checks["postgres"] = f"error: {exc}"
        healthy = False

    # ── InventoryService construction ─────────────────────────────────────────
    try:
        from cerip.bootstrap import build_inventory_service
        from cerip.persistence.database import get_session
        db = get_session()
        try:
            build_inventory_service(db)
            checks["inventory_service"] = "ok"
        finally:
            db.close()
    except Exception as exc:
        checks["inventory_service"] = f"error: {exc}"
        healthy = False

    status_code = 200 if healthy else 503
    return JSONResponse(
        content={"status": "ready" if healthy else "unavailable", "checks": checks},
        status_code=status_code,
    )
