"""FastAPI test client tests for graph endpoints."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from cerip.api.app import create_app


@pytest.fixture()
def client(monkeypatch):
    monkeypatch.delenv("NEO4J_URI", raising=False)
    monkeypatch.setenv("DATABASE_URL", "sqlite:///:memory:")
    app = create_app()
    return TestClient(app)


def test_graph_health_not_configured(client):
    response = client.get("/api/v1/graph/health")
    assert response.status_code == 200
    assert response.json()["status"] == "not_configured"


def test_graph_stats_not_configured(client):
    response = client.get("/api/v1/graph/stats")
    assert response.status_code == 200
    assert response.json()["status"] == "not_configured"


def test_graph_project_503_when_not_configured(client):
    response = client.post("/api/v1/graph/project", json={})
    assert response.status_code == 503
    assert "Neo4j not configured" in response.json()["detail"]


# --- Explorer endpoints return 503 when NEO4J_URI unset ---

def test_get_projects_503_when_not_configured(client):
    response = client.get("/api/v1/graph/projects")
    assert response.status_code == 503
    assert "Neo4j not configured" in response.json()["detail"]


def test_get_project_graph_503_when_not_configured(client):
    response = client.get("/api/v1/graph/project/my-project-123")
    assert response.status_code == 503
    assert "Neo4j not configured" in response.json()["detail"]


def test_get_neighbors_503_when_not_configured(client):
    response = client.get("/api/v1/graph/neighbors/some-uuid-here")
    assert response.status_code == 503
    assert "Neo4j not configured" in response.json()["detail"]


def test_get_node_503_when_not_configured(client):
    response = client.get("/api/v1/graph/node/some-uuid-here")
    assert response.status_code == 503
    assert "Neo4j not configured" in response.json()["detail"]


def test_search_503_when_not_configured(client):
    response = client.get("/api/v1/graph/search?q=test")
    assert response.status_code == 503
    assert "Neo4j not configured" in response.json()["detail"]


def test_graph_explorer_page_returns_200(client):
    response = client.get("/explorer/graph")
    assert response.status_code == 200
    assert b"graph-root" in response.content
