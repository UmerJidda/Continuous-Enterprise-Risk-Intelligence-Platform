"""GraphProjectionService — orchestrates asset projection from PostgreSQL into Neo4j."""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone

from cerip.graph.application.projectors import ProjectionOutput
from cerip.graph.application.projectors.cloudsql_projector import CloudSQLProjector
from cerip.graph.application.projectors.compute_instance_projector import ComputeInstanceProjector
from cerip.graph.application.projectors.firewall_rule_projector import FirewallRuleProjector
from cerip.graph.application.projectors.gke_cluster_projector import GKEClusterProjector
from cerip.graph.application.projectors.load_balancer_projector import LoadBalancerProjector
from cerip.graph.application.projectors.service_account_projector import ServiceAccountProjector
from cerip.graph.application.projectors.static_ip_projector import StaticIPProjector
from cerip.graph.application.projectors.storage_bucket_projector import StorageBucketProjector
from cerip.graph.application.projectors.subnet_projector import SubnetProjector
from cerip.graph.application.projectors.vpc_projector import VpcProjector
from cerip.graph.domain.enums.node_label import NodeLabel
from cerip.graph.domain.enums.relationship_type import RelationshipType
from cerip.graph.domain.models.graph_node import GraphNode
from cerip.graph.domain.models.graph_relationship import GraphRelationship
from cerip.graph.ports.graph_repository import GraphRepositoryPort
from cerip.inventory.ports import AssetRepositoryPort
from cerip.models.enums import AssetType

logger = logging.getLogger(__name__)

_PROJECTORS: dict = {
    AssetType.GCE_INSTANCE: ComputeInstanceProjector(),
    AssetType.CLOUD_STORAGE_BUCKET: StorageBucketProjector(),
    AssetType.CLOUD_SQL_INSTANCE: CloudSQLProjector(),
    AssetType.GCP_VPC_NETWORK: VpcProjector(),
    AssetType.GCP_SUBNET: SubnetProjector(),
    AssetType.GCP_FIREWALL_RULE: FirewallRuleProjector(),
    AssetType.GCP_STATIC_IP: StaticIPProjector(),
    AssetType.GCP_SERVICE_ACCOUNT: ServiceAccountProjector(),
    AssetType.GCP_LOAD_BALANCER: LoadBalancerProjector(),
    AssetType.GKE_CLUSTER: GKEClusterProjector(),
}

_PAGE_SIZE = 500


@dataclass
class ProjectionSummary:
    run_id: str | None
    account_id: str
    assets_total: int = 0
    nodes_created: int = 0
    nodes_updated: int = 0
    nodes_deleted: int = 0
    relationships_upserted: int = 0
    relationships_deleted: int = 0
    errors: list[str] = field(default_factory=list)
    duration_seconds: float = 0.0


class GraphProjectionService:
    def __init__(
        self,
        graph_repo: GraphRepositoryPort,
        asset_repo: AssetRepositoryPort,
    ) -> None:
        self._graph = graph_repo
        self._assets = asset_repo

    def project_account(
        self, account_id: str, run_id: str | None = None
    ) -> ProjectionSummary:
        """Project all active assets for account_id into Neo4j. Incremental."""
        start = time.monotonic()
        summary = ProjectionSummary(run_id=run_id, account_id=account_id)

        all_assets = []
        offset = 0
        while True:
            page = self._assets.list_active(
                account_id=account_id, limit=_PAGE_SIZE, offset=offset
            )
            all_assets.extend(page)
            if len(page) < _PAGE_SIZE:
                break
            offset += _PAGE_SIZE

        summary.assets_total = len(all_assets)

        # Build lookup: native_id → asset_id (primary key match)
        asset_lookup: dict[str, str] = {a.native_id: a.asset_id for a in all_assets}

        # Augment lookup with GCP self-links.
        # GCP cross-resource references (subnet_id, network_id, etc.) are stored as
        # self-links (full resource URLs), not numeric IDs. The GCP API includes
        # `selfLink` in every Compute resource response; it is stored in metadata.raw.
        for asset in all_assets:
            self_link = asset.metadata.raw.get("selfLink")
            if self_link:
                asset_lookup[self_link] = asset.asset_id
            # Service accounts: also index by email so VM → SA resolution works
            email = getattr(asset.metadata, "iam_principal", None)
            if email:
                asset_lookup[email] = asset.asset_id
            # Static IPs: index by the IP address string for USES_STATIC_IP
            if asset.asset_type == AssetType.GCP_STATIC_IP:
                ip_addr = asset.metadata.raw.get("address")
                if ip_addr:
                    asset_lookup[ip_addr] = asset.asset_id

        def resolve(native_id: str) -> str | None:
            return asset_lookup.get(native_id)

        # Synthetic project node
        projected_uuids: set[str] = set()
        if all_assets:
            project_node = GraphNode(
                asset_uuid=f"project:gcp:{account_id}",
                label=NodeLabel.PROJECT,
                provider="gcp",
                resource_type="gcp_project",
                display_name=account_id,
                project_id=account_id,
                region="global",
                last_seen_at=datetime.now(timezone.utc),
            )
            self._graph.upsert_node(project_node)
            projected_uuids.add(f"project:gcp:{account_id}")

        projected_rels: list[GraphRelationship] = []

        for asset in all_assets:
            projector = _PROJECTORS.get(asset.asset_type)
            if projector is None:
                continue

            try:
                output: ProjectionOutput = projector.project(asset, resolve)
                exists = self._graph.node_exists(output.node.asset_uuid)
                self._graph.upsert_node(output.node)
                if exists:
                    summary.nodes_updated += 1
                else:
                    summary.nodes_created += 1
                projected_uuids.add(output.node.asset_uuid)
                projected_rels.extend(output.relationships)
            except Exception as exc:  # noqa: BLE001
                summary.errors.append(f"{asset.asset_id}: {exc}")
                logger.warning("Projection error for asset %s: %s", asset.asset_id, exc)

        # Supplementary USES_STATIC_IP detection.
        # Projectors process one resource at a time and cannot emit relationships where
        # the initiating direction belongs to a different resource type. GCP static IP
        # resources carry a `users` field (list of self-links of VMs/LBs holding the
        # address). Iterating here avoids adding cross-resource awareness to projectors.
        for asset in all_assets:
            if asset.asset_type == AssetType.GCP_STATIC_IP:
                for user_self_link in asset.metadata.raw.get("users", []):
                    user_uuid = resolve(user_self_link)
                    if user_uuid:
                        projected_rels.append(GraphRelationship(
                            source_uuid=user_uuid,
                            target_uuid=asset.asset_id,
                            relationship_type=RelationshipType.USES_STATIC_IP,
                        ))

        for rel in projected_rels:
            try:
                self._graph.upsert_relationship(rel)
                summary.relationships_upserted += 1
            except Exception as exc:  # noqa: BLE001
                summary.errors.append(f"rel {rel.source_uuid}→{rel.target_uuid}: {exc}")

        # Stale node deletion
        existing_uuids = self._graph.get_node_uuids_for_project(account_id)
        stale_uuids = existing_uuids - projected_uuids
        for stale_uuid in stale_uuids:
            try:
                self._graph.delete_node(stale_uuid)
                summary.nodes_deleted += 1
            except Exception as exc:  # noqa: BLE001
                summary.errors.append(f"delete {stale_uuid}: {exc}")

        summary.duration_seconds = round(time.monotonic() - start, 3)
        logger.info(
            "Graph projection complete | run=%s account=%s total=%d "
            "created=%d updated=%d deleted=%d rels=%d errors=%d duration=%.3fs",
            run_id,
            account_id,
            summary.assets_total,
            summary.nodes_created,
            summary.nodes_updated,
            summary.nodes_deleted,
            summary.relationships_upserted,
            len(summary.errors),
            summary.duration_seconds,
        )
        return summary

    def project_all_accounts(self) -> list[ProjectionSummary]:
        """Manual full projection across all discovered accounts."""
        all_assets = self._assets.list_active(limit=10000)
        account_ids = {a.account_id for a in all_assets if a.account_id}
        return [self.project_account(account_id) for account_id in account_ids]
