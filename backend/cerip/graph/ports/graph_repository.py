"""GraphRepositoryPort — the only graph persistence abstraction the application layer sees."""

from __future__ import annotations

from typing import Protocol, runtime_checkable

from cerip.graph.domain.enums.relationship_type import RelationshipType
from cerip.graph.domain.models.graph_node import GraphNode
from cerip.graph.domain.models.graph_relationship import GraphRelationship


@runtime_checkable
class GraphRepositoryPort(Protocol):
    def upsert_node(self, node: GraphNode) -> None: ...

    def delete_node(self, asset_uuid: str) -> None: ...

    def upsert_relationship(self, rel: GraphRelationship) -> None: ...

    def delete_relationship(
        self,
        source_uuid: str,
        target_uuid: str,
        rel_type: RelationshipType,
    ) -> None: ...

    def get_node_uuids_for_project(self, project_id: str) -> set[str]: ...

    def node_exists(self, asset_uuid: str) -> bool: ...

    def get_node_count(self) -> int: ...

    def get_relationship_count(self) -> int: ...

    def get_label_counts(self) -> dict[str, int]: ...

    def get_relationship_type_counts(self) -> dict[str, int]: ...

    def health_check(self) -> bool: ...

    def setup_constraints_and_indexes(self) -> None: ...
