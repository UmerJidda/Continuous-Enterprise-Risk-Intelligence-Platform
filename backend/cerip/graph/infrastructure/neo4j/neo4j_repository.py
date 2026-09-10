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
