from __future__ import annotations

from typing import Callable

from cerip.graph.application.projectors import ProjectionOutput
from cerip.graph.domain.enums.node_label import NodeLabel
from cerip.graph.domain.enums.relationship_type import RelationshipType
from cerip.graph.domain.models.graph_node import GraphNode
from cerip.graph.domain.models.graph_relationship import GraphRelationship
from cerip.models.asset import Asset


class FirewallRuleProjector:
    def project(self, asset: Asset, resolve: Callable[[str], str | None]) -> ProjectionOutput:
        node = GraphNode(
            asset_uuid=asset.asset_id,
            label=NodeLabel.FIREWALL_RULE,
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

        # HAS_FIREWALL_RULE: VPC → FirewallRule (source is the VPC)
        network_native_id = getattr(asset.metadata, "network_id", None)
        if network_native_id:
            vpc_uuid = resolve(network_native_id)
            if vpc_uuid:
                relationships.append(GraphRelationship(
                    source_uuid=vpc_uuid,
                    target_uuid=asset.asset_id,
                    relationship_type=RelationshipType.HAS_FIREWALL_RULE,
                ))

        return ProjectionOutput(node=node, relationships=relationships)
