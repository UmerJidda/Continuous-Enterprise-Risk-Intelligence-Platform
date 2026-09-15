"""Response DTOs for graph explorer API endpoints."""

from __future__ import annotations

from pydantic import BaseModel


class GraphNodeResponse(BaseModel):
    asset_uuid: str
    label: str
    provider: str
    resource_type: str
    display_name: str
    project_id: str
    region: str
    last_seen_at: str | None = None


class GraphRelationshipResponse(BaseModel):
    source_uuid: str
    target_uuid: str
    relationship_type: str
    properties: dict = {}


class GraphDataResponse(BaseModel):
    nodes: list[GraphNodeResponse]
    relationships: list[GraphRelationshipResponse]


class ProjectInfo(BaseModel):
    project_id: str
    asset_uuid: str
    node_count: int


class NodeDetailsResponse(BaseModel):
    node: GraphNodeResponse
    relationships: list[GraphRelationshipResponse]
    neighbors: list[GraphNodeResponse]
