"""
GCP Multi-Resource Normalizers — v0.6.0.

Each normalizer converts a list of Raw* models to list[tuple[str, AssetCreate]].
The tuple contains (asset_id, AssetCreate) so callers can use the pre-computed
asset_id without re-deriving it.

Pattern matches ComputeInstanceNormalizer in normalizer.py.
"""

from __future__ import annotations

import logging

from cerip.discovery.gcp.models import (
    RawCloudSQLInstance,
    RawFirewallRule,
    RawGKECluster,
    RawLoadBalancer,
    RawServiceAccount,
    RawStaticIP,
    RawStorageBucket,
    RawSubnet,
    RawVPCNetwork,
)
from cerip.models.asset import AssetCreate, AssetMetadata
from cerip.models.enums import AssetState, AssetType, CloudProvider
from cerip.validation.identity import generate_asset_id

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Storage Bucket
# ---------------------------------------------------------------------------


class StorageBucketNormalizer:
    def normalize(self, items: list[RawStorageBucket]) -> list[tuple[str, AssetCreate]]:
        results: list[tuple[str, AssetCreate]] = []
        for item in items:
            native_id = item.bucket_id.strip()
            if not native_id:
                logger.warning("Skipping bucket with empty bucket_id: %r", item.name)
                continue
            asset_id = generate_asset_id(CloudProvider.GCP, AssetType.CLOUD_STORAGE_BUCKET, native_id)
            metadata = AssetMetadata(
                public_ip=False,
                public_access=item.public_access,
                region=item.location.lower() if item.location else None,
                tags=item.labels,
                raw={
                    "storage_class": item.storage_class,
                    "location": item.location,
                    **item.raw,
                },
                # Relationship fields preserved for Phase 2 graph projection
                project_id=item.project_id or None,
            )
            create = AssetCreate(
                provider=CloudProvider.GCP,
                asset_type=AssetType.CLOUD_STORAGE_BUCKET,
                native_id=native_id,
                name=item.name or None,
                region=item.location.lower() if item.location else None,
                account_id=item.project_id or None,
                state=AssetState.ACTIVE,
                metadata=metadata,
            )
            results.append((asset_id, create))
        return results


# ---------------------------------------------------------------------------
# Cloud SQL
# ---------------------------------------------------------------------------


class CloudSQLNormalizer:
    def normalize(self, items: list[RawCloudSQLInstance]) -> list[tuple[str, AssetCreate]]:
        results: list[tuple[str, AssetCreate]] = []
        for item in items:
            native_id = item.instance_id.strip()
            if not native_id:
                logger.warning("Skipping Cloud SQL instance with empty instance_id")
                continue
            asset_id = generate_asset_id(CloudProvider.GCP, AssetType.CLOUD_SQL_INSTANCE, native_id)
            state = _map_sql_state(item.state)
            # Extract VPC ID for network relationship projection
            vpc_id: str | None = None
            ip_config = item.raw.get("settings", {}).get("ipConfiguration", {})
            private_network = ip_config.get("privateNetwork")
            if private_network:
                vpc_id = private_network

            metadata = AssetMetadata(
                public_ip=item.public_ip,
                public_access=item.public_ip,
                region=item.region or None,
                tags=item.labels,
                raw={
                    "database_version": item.database_version,
                    "tier": item.tier,
                    "state": item.state,
                    "backup_enabled": item.backup_enabled,
                    "labels": item.labels,
                    **item.raw,
                },
                # Relationship fields preserved for Phase 2 graph projection
                vpc_id=vpc_id,
                project_id=item.project_id or None,
            )
            create = AssetCreate(
                provider=CloudProvider.GCP,
                asset_type=AssetType.CLOUD_SQL_INSTANCE,
                native_id=native_id,
                name=item.name or None,
                region=item.region or None,
                account_id=item.project_id or None,
                state=state,
                metadata=metadata,
            )
            results.append((asset_id, create))
        return results


def _map_sql_state(state: str) -> AssetState:
    upper = state.upper()
    if upper == "RUNNABLE":
        return AssetState.ACTIVE
    if upper == "SUSPENDED":
        return AssetState.DELETED
    return AssetState.UNKNOWN


# ---------------------------------------------------------------------------
# VPC Network
# ---------------------------------------------------------------------------


class VPCNetworkNormalizer:
    def normalize(self, items: list[RawVPCNetwork]) -> list[tuple[str, AssetCreate]]:
        results: list[tuple[str, AssetCreate]] = []
        for item in items:
            native_id = item.network_id.strip()
            if not native_id:
                logger.warning("Skipping VPC network with empty network_id: %r", item.name)
                continue
            asset_id = generate_asset_id(CloudProvider.GCP, AssetType.GCP_VPC_NETWORK, native_id)
            metadata = AssetMetadata(
                public_ip=False,
                public_access=False,
                region=None,
                tags={},
                raw={
                    "auto_create_subnetworks": item.auto_create_subnetworks,
                    "routing_mode": item.routing_mode,
                    **item.raw,
                },
                # Relationship fields preserved for Phase 2 graph projection
                project_id=item.project_id or None,
                auto_create_subnetworks=item.auto_create_subnetworks,
            )
            create = AssetCreate(
                provider=CloudProvider.GCP,
                asset_type=AssetType.GCP_VPC_NETWORK,
                native_id=native_id,
                name=item.name or None,
                region=None,
                account_id=item.project_id or None,
                state=AssetState.ACTIVE,
                metadata=metadata,
            )
            results.append((asset_id, create))
        return results


# ---------------------------------------------------------------------------
# Subnet
# ---------------------------------------------------------------------------


class SubnetNormalizer:
    def normalize(self, items: list[RawSubnet]) -> list[tuple[str, AssetCreate]]:
        results: list[tuple[str, AssetCreate]] = []
        for item in items:
            native_id = item.subnet_id.strip()
            if not native_id:
                logger.warning("Skipping subnet with empty subnet_id: %r", item.name)
                continue
            asset_id = generate_asset_id(CloudProvider.GCP, AssetType.GCP_SUBNET, native_id)
            metadata = AssetMetadata(
                public_ip=False,
                public_access=False,
                region=item.region or None,
                tags={},
                raw={
                    "ip_cidr_range": item.ip_cidr_range,
                    "network": item.network,
                    "private_ip_google_access": item.private_ip_google_access,
                    **item.raw,
                },
                # Relationship fields preserved for Phase 2 graph projection
                network_id=item.network or None,  # parent VPC self_link
                vpc_id=item.network or None,
                project_id=item.project_id or None,
            )
            create = AssetCreate(
                provider=CloudProvider.GCP,
                asset_type=AssetType.GCP_SUBNET,
                native_id=native_id,
                name=item.name or None,
                region=item.region or None,
                account_id=item.project_id or None,
                state=AssetState.ACTIVE,
                metadata=metadata,
            )
            results.append((asset_id, create))
        return results


# ---------------------------------------------------------------------------
# Firewall Rule
# ---------------------------------------------------------------------------


class FirewallNormalizer:
    def normalize(self, items: list[RawFirewallRule]) -> list[tuple[str, AssetCreate]]:
        results: list[tuple[str, AssetCreate]] = []
        for item in items:
            native_id = item.rule_id.strip()
            if not native_id:
                logger.warning("Skipping firewall rule with empty rule_id: %r", item.name)
                continue
            asset_id = generate_asset_id(CloudProvider.GCP, AssetType.GCP_FIREWALL_RULE, native_id)
            state = AssetState.DELETED if item.disabled else AssetState.ACTIVE
            metadata = AssetMetadata(
                public_ip=False,
                public_access=False,
                region=None,
                tags={},
                raw={
                    "direction": item.direction,
                    "priority": item.priority,
                    "network": item.network,
                    "allows": item.allows,
                    "target_tags": item.target_tags,
                    "source_ranges": item.source_ranges,
                    **item.raw,
                },
                # Relationship fields preserved for Phase 2 graph projection
                network_id=item.network or None,  # parent VPC self_link
                direction=item.direction or None,
                priority=item.priority,
                target_tags=item.target_tags,
                source_ranges=item.source_ranges,
                firewall_network=item.network or None,
            )
            create = AssetCreate(
                provider=CloudProvider.GCP,
                asset_type=AssetType.GCP_FIREWALL_RULE,
                native_id=native_id,
                name=item.name or None,
                region=None,
                account_id=item.project_id or None,
                state=state,
                metadata=metadata,
            )
            results.append((asset_id, create))
        return results


# ---------------------------------------------------------------------------
# Static IP
# ---------------------------------------------------------------------------


class StaticIPNormalizer:
    def normalize(self, items: list[RawStaticIP]) -> list[tuple[str, AssetCreate]]:
        results: list[tuple[str, AssetCreate]] = []
        for item in items:
            native_id = item.address_id.strip()
            if not native_id:
                logger.warning("Skipping static IP with empty address_id: %r", item.name)
                continue
            asset_id = generate_asset_id(CloudProvider.GCP, AssetType.GCP_STATIC_IP, native_id)
            region = item.region if item.region else "global"
            is_external = item.address_type.upper() == "EXTERNAL"
            network_tier = item.raw.get("networkTier")
            metadata = AssetMetadata(
                public_ip=is_external,
                public_access=is_external,
                region=region or None,
                tags={},
                raw={
                    "address": item.address,
                    "status": item.status,
                    "address_type": item.address_type,
                    "subnetwork": item.subnetwork,
                    **item.raw,
                },
                # Relationship fields preserved for Phase 2 graph projection
                network_tier=network_tier or None,
            )
            create = AssetCreate(
                provider=CloudProvider.GCP,
                asset_type=AssetType.GCP_STATIC_IP,
                native_id=native_id,
                name=item.name or None,
                region=region or None,
                account_id=item.project_id or None,
                state=AssetState.ACTIVE,
                metadata=metadata,
            )
            results.append((asset_id, create))
        return results


# ---------------------------------------------------------------------------
# Service Account
# ---------------------------------------------------------------------------


class ServiceAccountNormalizer:
    def normalize(self, items: list[RawServiceAccount]) -> list[tuple[str, AssetCreate]]:
        results: list[tuple[str, AssetCreate]] = []
        for item in items:
            native_id = item.unique_id.strip()
            if not native_id:
                logger.warning("Skipping service account with empty unique_id: %r", item.email)
                continue
            asset_id = generate_asset_id(CloudProvider.GCP, AssetType.GCP_SERVICE_ACCOUNT, native_id)
            state = AssetState.DELETED if item.disabled else AssetState.ACTIVE
            metadata = AssetMetadata(
                public_ip=False,
                public_access=False,
                region=None,
                tags={},
                raw={
                    "email": item.email,
                    "display_name": item.display_name,
                    "disabled": item.disabled,
                    **item.raw,
                },
                # Relationship fields preserved for Phase 2 graph projection
                project_id=item.project_id or None,
                unique_id=item.unique_id or None,
                iam_principal=item.email or None,
            )
            create = AssetCreate(
                provider=CloudProvider.GCP,
                asset_type=AssetType.GCP_SERVICE_ACCOUNT,
                native_id=native_id,
                name=item.email or None,
                region=None,
                account_id=item.project_id or None,
                state=state,
                metadata=metadata,
            )
            results.append((asset_id, create))
        return results


# ---------------------------------------------------------------------------
# GKE Cluster
# ---------------------------------------------------------------------------


class GKEClusterNormalizer:
    def normalize(self, items: list[RawGKECluster]) -> list[tuple[str, AssetCreate]]:
        results: list[tuple[str, AssetCreate]] = []
        for item in items:
            native_id = item.cluster_id.strip()
            if not native_id:
                logger.warning("Skipping GKE cluster with empty cluster_id: %r", item.name)
                continue
            asset_id = generate_asset_id(CloudProvider.GCP, AssetType.GKE_CLUSTER, native_id)
            state = _map_gke_state(item.status)
            is_public = not item.private_cluster
            # Extract network and subnet for relationship projection
            gke_network_id = item.raw.get("network") or item.raw.get("networkConfig", {}).get("network")
            gke_subnet_id = item.raw.get("subnetwork") or item.raw.get("networkConfig", {}).get("subnetwork")
            # Node pools list for relationship projection
            node_pools = [np.get("name") for np in item.raw.get("nodePools", []) if np.get("name")]

            metadata = AssetMetadata(
                public_ip=is_public,
                public_access=is_public,
                region=item.location or None,
                tags={},
                raw={
                    "status": item.status,
                    "node_count": item.node_count,
                    "master_version": item.master_version,
                    "autopilot": item.autopilot,
                    "private_cluster": item.private_cluster,
                    **item.raw,
                },
                # Relationship fields preserved for Phase 2 graph projection
                network_id=gke_network_id or None,
                subnet_id=gke_subnet_id or None,
                node_pools=node_pools if node_pools else None,
                cluster_name=item.name or None,
            )
            create = AssetCreate(
                provider=CloudProvider.GCP,
                asset_type=AssetType.GKE_CLUSTER,
                native_id=native_id,
                name=item.name or None,
                region=item.location or None,
                account_id=item.project_id or None,
                state=state,
                metadata=metadata,
            )
            results.append((asset_id, create))
        return results


def _map_gke_state(status: str) -> AssetState:
    upper = status.upper()
    if upper == "RUNNING":
        return AssetState.ACTIVE
    if upper in {"STOPPING", "DEGRADED", "ERROR"}:
        return AssetState.DELETED
    return AssetState.UNKNOWN


# ---------------------------------------------------------------------------
# Load Balancer
# ---------------------------------------------------------------------------


class LoadBalancerNormalizer:
    def normalize(self, items: list[RawLoadBalancer]) -> list[tuple[str, AssetCreate]]:
        results: list[tuple[str, AssetCreate]] = []
        for item in items:
            native_id = item.url_map_id.strip()
            if not native_id:
                logger.warning("Skipping load balancer with empty url_map_id: %r", item.name)
                continue
            asset_id = generate_asset_id(CloudProvider.GCP, AssetType.GCP_LOAD_BALANCER, native_id)
            # Extract backend services and forwarding rules for graph projection
            backend_services = [
                bs.get("name") or bs.get("selfLink")
                for bs in item.raw.get("backendServices", [])
                if bs.get("name") or bs.get("selfLink")
            ]
            forwarding_rules = [
                fr.get("name") or fr.get("selfLink")
                for fr in item.raw.get("forwardingRules", [])
                if fr.get("name") or fr.get("selfLink")
            ]

            metadata = AssetMetadata(
                public_ip=True,
                public_access=True,
                region=None,
                tags={},
                raw={
                    "name": item.name,
                    **item.raw,
                },
                # Relationship fields preserved for Phase 2 graph projection
                backend_services=backend_services if backend_services else None,
                forwarding_rules=forwarding_rules if forwarding_rules else None,
            )
            create = AssetCreate(
                provider=CloudProvider.GCP,
                asset_type=AssetType.GCP_LOAD_BALANCER,
                native_id=native_id,
                name=item.name or None,
                region=None,
                account_id=item.project_id or None,
                state=AssetState.ACTIVE,
                metadata=metadata,
            )
            results.append((asset_id, create))
        return results
