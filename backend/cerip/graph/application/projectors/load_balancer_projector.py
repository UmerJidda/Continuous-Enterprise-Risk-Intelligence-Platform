from __future__ import annotations

from typing import Callable

from cerip.graph.application.projectors import ProjectionOutput
from cerip.graph.domain.enums.node_label import NodeLabel
from cerip.graph.domain.enums.relationship_type import RelationshipType
from cerip.graph.domain.models.graph_node import GraphNode
from cerip.graph.domain.models.graph_relationship import GraphRelationship
from cerip.models.asset import Asset


class LoadBalancerProjector:
    def project(self, asset: Asset, resolve: Callable[[str], str | None]) -> ProjectionOutput:
        node = GraphNode(
            asset_uuid=asset.asset_id,
            label=NodeLabel.LOAD_BALANCER,
            provider=asset.provider.value,
            resource_type=asset.asset_type.value,
            display_name=asset.name or asset.native_id,
            project_id=asset.account_id or "",
            region=asset.region or "global",
            last_seen_at=asset.last_seen,
        )
        relationships: list[GraphRelationship] = []

        if asset.account_id:
            relationships.append(GraphRelationship(
                source_uuid=asset.asset_id,
                target_uuid=f"project:gcp:{asset.account_id}",
                relationship_type=RelationshipType.HOSTED_IN_PROJECT,
            ))

        # LOAD_BALANCES and USES_STATIC_IP require resolved native_ids not available
        # in v0.7.0 — backend_services are self-links, not asset native_ids.
        # Deferred to a future projection enhancement.

        return ProjectionOutput(node=node, relationships=relationships)
