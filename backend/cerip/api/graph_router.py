"""Graph API endpoints — /api/v1/graph"""

from __future__ import annotations

import logging

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel

from cerip.graph.api.dtos import (
    GraphDataResponse,
    GraphNodeResponse,
    GraphRelationshipResponse,
    NodeDetailsResponse,
    ProjectInfo,
)

router = APIRouter(prefix="/api/v1/graph", tags=["graph"])
logger = logging.getLogger(__name__)


def _is_neo4j_up():
    from cerip.graph.infrastructure.neo4j.neo4j_client import is_neo4j_configured
    return is_neo4j_configured()


def _get_graph_repo():
    from cerip.graph.infrastructure.neo4j.neo4j_client import get_neo4j_driver
    from cerip.graph.infrastructure.neo4j.neo4j_repository import Neo4jGraphRepository
    return Neo4jGraphRepository(get_neo4j_driver())


def _node_to_response(d: dict) -> GraphNodeResponse:
    return GraphNodeResponse(**d)


def _rel_to_response(d: dict) -> GraphRelationshipResponse:
    return GraphRelationshipResponse(
        source_uuid=d["source_uuid"],
        target_uuid=d["target_uuid"],
        relationship_type=d["relationship_type"],
        properties=d.get("properties", {}),
    )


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


@router.get("/projects", response_model=list[ProjectInfo])
def get_projects() -> list[ProjectInfo]:
    if not _is_neo4j_up():
        raise HTTPException(status_code=503, detail="Neo4j not configured")
    try:
        repo = _get_graph_repo()
        projects = repo.get_projects()
        result = []
        for p in projects:
            project_id = p.get("project_id") or p.get("display_name") or ""
            _, nodes, _ = repo.get_neighbors(p["asset_uuid"])
            result.append(ProjectInfo(
                project_id=project_id,
                asset_uuid=p["asset_uuid"],
                node_count=len(nodes) + 1,  # +1 for the Project node itself
            ))
        return result
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@router.get("/project/{project_id}", response_model=GraphDataResponse)
def get_project_graph(project_id: str) -> GraphDataResponse:
    if not _is_neo4j_up():
        raise HTTPException(status_code=503, detail="Neo4j not configured")
    try:
        repo = _get_graph_repo()
        nodes, rels = repo.get_project_graph(project_id)
        return GraphDataResponse(
            nodes=[_node_to_response(n) for n in nodes],
            relationships=[_rel_to_response(r) for r in rels],
        )
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@router.get("/neighbors/{asset_uuid:path}", response_model=NodeDetailsResponse)
def get_neighbors(asset_uuid: str) -> NodeDetailsResponse:
    if not _is_neo4j_up():
        raise HTTPException(status_code=503, detail="Neo4j not configured")
    try:
        repo = _get_graph_repo()
        center, neighbors, rels = repo.get_neighbors(asset_uuid)
        if center is None:
            raise HTTPException(status_code=404, detail=f"Node {asset_uuid!r} not found")
        return NodeDetailsResponse(
            node=_node_to_response(center),
            relationships=[_rel_to_response(r) for r in rels],
            neighbors=[_node_to_response(n) for n in neighbors],
        )
    except HTTPException:
        raise
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@router.get("/node/{asset_uuid:path}", response_model=GraphNodeResponse)
def get_node(asset_uuid: str) -> GraphNodeResponse:
    if not _is_neo4j_up():
        raise HTTPException(status_code=503, detail="Neo4j not configured")
    try:
        repo = _get_graph_repo()
        node = repo.get_node(asset_uuid)
        if node is None:
            raise HTTPException(status_code=404, detail=f"Node {asset_uuid!r} not found")
        return _node_to_response(node)
    except HTTPException:
        raise
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@router.get("/search", response_model=list[GraphNodeResponse])
def search_nodes(q: str = Query(..., min_length=1), limit: int = Query(20, ge=1, le=100)) -> list[GraphNodeResponse]:
    if not _is_neo4j_up():
        raise HTTPException(status_code=503, detail="Neo4j not configured")
    try:
        repo = _get_graph_repo()
        nodes = repo.search_nodes(q, limit=limit)
        return [_node_to_response(n) for n in nodes]
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@router.get("/summary")
def graph_summary() -> dict:
    if not _is_neo4j_up():
        return {"projects": 0, "assets": 0, "relationships": 0, "resource_types": 0, "providers": []}
    try:
        repo = _get_graph_repo()
        node_count = repo.get_node_count()
        rel_count = repo.get_relationship_count()
        label_counts = repo.get_label_counts()
        projects = repo.get_projects()
        # Exclude the synthetic Project node type from resource_types count
        resource_types = len({k for k in label_counts if k not in ("Asset", "Project")})
        providers = list({p.get("provider", "gcp") for p in projects if p.get("provider")}) or ["gcp"]
        return {
            "projects": len(projects),
            "assets": node_count,
            "relationships": rel_count,
            "resource_types": resource_types,
            "providers": providers,
        }
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=500, detail=str(exc)) from exc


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
