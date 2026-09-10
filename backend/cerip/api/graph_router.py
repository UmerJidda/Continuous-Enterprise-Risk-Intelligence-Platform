"""Graph API endpoints — /api/v1/graph"""

from __future__ import annotations

import logging

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

router = APIRouter(prefix="/api/v1/graph", tags=["graph"])
logger = logging.getLogger(__name__)


class ProjectionRequest(BaseModel):
    account_id: str | None = None


class ProjectionResponse(BaseModel):
    status: str
    summaries: list[dict]


@router.post("/project", response_model=ProjectionResponse)
def run_projection(request: ProjectionRequest) -> ProjectionResponse:
    from cerip.bootstrap import build_inventory_service
    from cerip.graph.application.services.graph_projection_service import GraphProjectionService
    from cerip.graph.infrastructure.neo4j.neo4j_client import (
        get_neo4j_driver,
        is_neo4j_configured,
    )
    from cerip.graph.infrastructure.neo4j.neo4j_repository import Neo4jGraphRepository
    from cerip.persistence.database import get_engine
    from sqlalchemy.orm import sessionmaker

    if not is_neo4j_configured():
        raise HTTPException(status_code=503, detail="Neo4j not configured")

    engine = get_engine()
    Session = sessionmaker(bind=engine)
    db = Session()
    try:
        inv_svc = build_inventory_service(db)
        driver = get_neo4j_driver()
        graph_repo = Neo4jGraphRepository(driver)
        svc = GraphProjectionService(graph_repo=graph_repo, asset_repo=inv_svc._assets)

        if request.account_id:
            summaries = [svc.project_account(request.account_id)]
        else:
            summaries = svc.project_all_accounts()
    finally:
        db.close()

    return ProjectionResponse(
        status="ok",
        summaries=[
            {
                "account_id": s.account_id,
                "nodes_created": s.nodes_created,
                "nodes_updated": s.nodes_updated,
                "nodes_deleted": s.nodes_deleted,
                "relationships_upserted": s.relationships_upserted,
                "errors": s.errors,
                "duration_seconds": s.duration_seconds,
            }
            for s in summaries
        ],
    )


@router.get("/health")
def graph_health() -> dict:
    from cerip.graph.infrastructure.neo4j.neo4j_client import (
        get_neo4j_driver,
        is_neo4j_configured,
    )

    if not is_neo4j_configured():
        return {"status": "not_configured"}
    try:
        driver = get_neo4j_driver()
        with driver.session() as session:
            session.run("RETURN 1")
        return {"status": "ok"}
    except Exception as exc:  # noqa: BLE001
        return {"status": "error", "detail": str(exc)}


@router.get("/stats")
def graph_stats() -> dict:
    from cerip.graph.infrastructure.neo4j.neo4j_client import (
        get_neo4j_driver,
        is_neo4j_configured,
    )
    from cerip.graph.infrastructure.neo4j.neo4j_repository import Neo4jGraphRepository

    if not is_neo4j_configured():
        return {"status": "not_configured"}
    try:
        driver = get_neo4j_driver()
        repo = Neo4jGraphRepository(driver)
        return {
            "status": "ok",
            "node_count": repo.get_node_count(),
            "relationship_count": repo.get_relationship_count(),
            "label_counts": repo.get_label_counts(),
            "relationship_type_counts": repo.get_relationship_type_counts(),
        }
    except Exception as exc:  # noqa: BLE001
        return {"status": "error", "detail": str(exc)}
