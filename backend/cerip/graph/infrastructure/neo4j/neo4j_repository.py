"""Neo4j implementation of GraphRepositoryPort."""

from __future__ import annotations

import logging

from neo4j import Driver

from cerip.graph.domain.enums.relationship_type import RelationshipType
from cerip.graph.domain.models.graph_node import GraphNode
from cerip.graph.domain.models.graph_relationship import GraphRelationship
from cerip.graph.infrastructure.neo4j import cypher_queries as q

logger = logging.getLogger(__name__)


class Neo4jGraphRepository:
    def __init__(self, driver: Driver) -> None:
        self._driver = driver

    def upsert_node(self, node: GraphNode) -> None:
        query = q.upsert_node_query(node.label.value)
        with self._driver.session() as session:
            session.run(
                query,
                asset_uuid=node.asset_uuid,
                properties=node.to_properties(),
            )

    def delete_node(self, asset_uuid: str) -> None:
        with self._driver.session() as session:
            session.run(q.DELETE_NODE, asset_uuid=asset_uuid)

    def upsert_relationship(self, rel: GraphRelationship) -> None:
        query = q.upsert_relationship_query(rel.relationship_type.value)
        with self._driver.session() as session:
            session.run(
                query,
                source_uuid=rel.source_uuid,
                target_uuid=rel.target_uuid,
                properties=rel.properties,
            )

    def delete_relationship(
        self,
        source_uuid: str,
        target_uuid: str,
        rel_type: RelationshipType,
    ) -> None:
        query = q.delete_relationship_query(rel_type.value)
        with self._driver.session() as session:
            session.run(
                query,
                source_uuid=source_uuid,
                target_uuid=target_uuid,
            )

    def get_node_uuids_for_project(self, project_id: str) -> set[str]:
        with self._driver.session() as session:
            result = session.run(q.GET_UUIDS_FOR_PROJECT, project_id=project_id)
            return {record["asset_uuid"] for record in result if record["asset_uuid"]}

    def node_exists(self, asset_uuid: str) -> bool:
        with self._driver.session() as session:
            result = session.run(q.NODE_EXISTS, asset_uuid=asset_uuid)
            record = result.single()
            return bool(record["exists"]) if record else False

    def get_node_count(self) -> int:
        with self._driver.session() as session:
            result = session.run(q.GET_NODE_COUNT)
            record = result.single()
            return int(record["count"]) if record else 0

    def get_relationship_count(self) -> int:
        with self._driver.session() as session:
            result = session.run(q.GET_RELATIONSHIP_COUNT)
            record = result.single()
            return int(record["count"]) if record else 0

    def get_label_counts(self) -> dict[str, int]:
        with self._driver.session() as session:
            result = session.run(q.GET_LABEL_COUNTS)
            return {record["label"]: int(record["count"]) for record in result}

    def get_relationship_type_counts(self) -> dict[str, int]:
        with self._driver.session() as session:
            result = session.run(q.GET_RELATIONSHIP_TYPE_COUNTS)
            return {record["rel_type"]: int(record["count"]) for record in result}

    def health_check(self) -> bool:
        try:
            with self._driver.session() as session:
                session.run(q.HEALTH_CHECK)
            return True
        except Exception:  # noqa: BLE001
            return False

    def setup_constraints_and_indexes(self) -> None:
        with self._driver.session() as session:
            for statement in q.SETUP_CONSTRAINTS:
                try:
                    session.run(statement)
                except Exception as exc:  # noqa: BLE001
                    logger.warning("Constraint/index setup warning: %s — %s", statement[:60], exc)

    # -----------------------------------------------------------------------
    # Explorer query methods
    # -----------------------------------------------------------------------

    @staticmethod
    def _record_to_node_dict(record: dict) -> dict:
        """Convert a raw Cypher record to a plain dict suitable for GraphNodeResponse."""
        labels: list[str] = list(record.get("labels") or [])
        specific = next((l for l in labels if l != "Asset"), "Unknown")
        return {
            "asset_uuid": record["asset_uuid"],
            "label": specific,
            "resource_type": record.get("resource_type") or "",
            "display_name": record.get("display_name") or "",
            "provider": record.get("provider") or "",
            "project_id": record.get("project_id") or "",
            "region": record.get("region") or "",
            "last_seen_at": str(record["last_seen_at"]) if record.get("last_seen_at") else None,
        }

    def get_projects(self) -> list[dict]:
        with self._driver.session() as session:
            result = session.run(q.GET_PROJECTS)
            return [dict(r) for r in result]

    def get_project_graph(self, project_id: str) -> tuple[list[dict], list[dict]]:
        project_uuid = f"project:gcp:{project_id}"
        with self._driver.session() as session:
            node_records = list(session.run(
                q.GET_PROJECT_GRAPH_NODES, project_id=project_id, project_uuid=project_uuid
            ))
            rel_records = list(session.run(q.GET_PROJECT_GRAPH_RELS, project_id=project_id))
        nodes = [self._record_to_node_dict(r) for r in node_records]
        rels = [
            {"source_uuid": r["source_uuid"], "target_uuid": r["target_uuid"], "relationship_type": r["rel_type"]}
            for r in rel_records
        ]
        return nodes, rels

    def get_neighbors(self, asset_uuid: str) -> tuple[dict | None, list[dict], list[dict]]:
        with self._driver.session() as session:
            center_rec = session.run(q.GET_NODE, asset_uuid=asset_uuid).single()
            neighbor_records = list(session.run(q.GET_NEIGHBORS, asset_uuid=asset_uuid))

        center = self._record_to_node_dict(center_rec) if center_rec else None
        neighbors = [self._record_to_node_dict(r) for r in neighbor_records]
        rels = [
            {"source_uuid": r["source_uuid"], "target_uuid": r["target_uuid"], "relationship_type": r["rel_type"]}
            for r in neighbor_records
        ]
        return center, neighbors, rels

    def get_node(self, asset_uuid: str) -> dict | None:
        with self._driver.session() as session:
            record = session.run(q.GET_NODE, asset_uuid=asset_uuid).single()
        return self._record_to_node_dict(record) if record else None

    def search_nodes(self, query: str, limit: int = 20) -> list[dict]:
        with self._driver.session() as session:
            result = session.run(q.SEARCH_NODES, query=query, limit=limit)
            return [self._record_to_node_dict(r) for r in result]

    def get_relationship_counts(self, asset_uuid: str) -> dict[str, int]:
        with self._driver.session() as session:
            result = session.run(q.GET_RELATIONSHIP_COUNTS_FOR_NODE, asset_uuid=asset_uuid)
            return {r["rel_type"]: int(r["count"]) for r in result}
