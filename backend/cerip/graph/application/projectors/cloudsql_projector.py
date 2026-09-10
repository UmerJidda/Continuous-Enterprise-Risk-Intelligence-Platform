from __future__ import annotations

from typing import Callable

from cerip.graph.application.projectors import ProjectionOutput
from cerip.graph.domain.enums.node_label import NodeLabel
from cerip.graph.domain.enums.relationship_type import RelationshipType
from cerip.graph.domain.models.graph_node import GraphNode
from cerip.graph.domain.models.graph_relationship import GraphRelationship
from cerip.models.asset import Asset


class CloudSQLProjector:
    def project(self, asset: Asset, resolve: Callable[[str], str | None]) -> ProjectionOutput:
        node = GraphNode(
            asset_uuid=asset.asset_id,
            label=NodeLabel.CLOUD_SQL_INSTANCE,
            provider=asset.provider.value,
            resource_type=asset.asset_type.value,
            display_name=asset.name or asset.native_id,
            project_id=asset.account_id or "",
            region=asset.region or "",
            last_seen_at=asset.last_seen,
        )
        relationships: list[GraphRelationship] = []

        if asset.account_id:
            relationships.append(GraphRelationship(
                source_uuid=asset.asset_id,
                target_uuid=f"project:gcp:{asset.account_id}",
                relationship_type=RelationshipType.HOSTED_IN_PROJECT,
            ))

        # Cloud SQL uses vpc_id (private network self-link) for network placement
        vpc_native_id = getattr(asset.metadata, "vpc_id", None)
        if vpc_native_id:
            vpc_uuid = resolve(vpc_native_id)
            if vpc_uuid:
                relationships.append(GraphRelationship(
                    source_uuid=asset.asset_id,
                    target_uuid=vpc_uuid,
                    relationship_type=RelationshipType.CONNECTED_TO_SUBNET,
                ))

        return ProjectionOutput(node=node, relationships=relationships)
