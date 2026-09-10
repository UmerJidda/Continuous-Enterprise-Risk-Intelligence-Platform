"""Tests for cypher_queries.py — no live Neo4j required."""

from __future__ import annotations

import pytest

from cerip.graph.infrastructure.neo4j import cypher_queries as q


def test_upsert_node_query_contains_label():
    query = q.upsert_node_query("ComputeInstance")
    assert "ComputeInstance" in query
    assert "MERGE" in query
    assert "asset_uuid" in query


def test_upsert_node_query_contains_asset_label():
    query = q.upsert_node_query("Subnet")
    assert "Asset" in query
    assert "Subnet" in query


def test_upsert_relationship_query_contains_rel_type():
    query = q.upsert_relationship_query("HOSTED_IN_PROJECT")
    assert "HOSTED_IN_PROJECT" in query
    assert "source_uuid" in query
    assert "target_uuid" in query


def test_upsert_relationship_query_non_empty():
    for rel_type in ["PART_OF_NETWORK", "CONNECTED_TO_SUBNET", "USES_SERVICE_ACCOUNT",
                     "USES_STATIC_IP", "HAS_FIREWALL_RULE", "LOAD_BALANCES"]:
        query = q.upsert_relationship_query(rel_type)
        assert rel_type in query
        assert len(query.strip()) > 0


def test_delete_node_query():
    assert "asset_uuid" in q.DELETE_NODE
    assert "DETACH DELETE" in q.DELETE_NODE


def test_get_uuids_for_project_query():
    assert "project_id" in q.GET_UUIDS_FOR_PROJECT
    assert "asset_uuid" in q.GET_UUIDS_FOR_PROJECT


def test_node_exists_query():
    assert "asset_uuid" in q.NODE_EXISTS


def test_setup_constraints_non_empty():
    assert len(q.SETUP_CONSTRAINTS) > 0
    for stmt in q.SETUP_CONSTRAINTS:
        assert len(stmt.strip()) > 0


def test_setup_constraints_include_unique():
    combined = " ".join(q.SETUP_CONSTRAINTS)
    assert "asset_uuid" in combined
    assert "UNIQUE" in combined


def test_health_check_query():
    assert len(q.HEALTH_CHECK.strip()) > 0


def test_delete_relationship_query_contains_type():
    query = q.delete_relationship_query("PART_OF_NETWORK")
    assert "PART_OF_NETWORK" in query
    assert "DELETE" in query
