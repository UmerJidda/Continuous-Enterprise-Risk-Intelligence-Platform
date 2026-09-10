"""Unit tests for all 10 resource projectors."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Callable

import pytest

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
from cerip.models.asset import Asset, AssetMetadata
from cerip.models.enums import AssetState, AssetType, CloudProvider

_NOW = datetime(2024, 1, 1, tzinfo=timezone.utc)


def _make_asset(
    asset_type: AssetType,
    asset_id: str = "abc123",
    name: str = "test-resource",
    native_id: str = "native-001",
    account_id: str = "my-project",
    region: str = "us-central1",
    **metadata_extra,
) -> Asset:
    metadata = AssetMetadata(**metadata_extra)
    return Asset(
        asset_id=asset_id,
        provider=CloudProvider.GCP,
        asset_type=asset_type,
        native_id=native_id,
        name=name,
        region=region,
        account_id=account_id,
        state=AssetState.ACTIVE,
        metadata=metadata,
        first_seen=_NOW,
        last_seen=_NOW,
    )


def _null_resolve(native_id: str) -> str | None:
    return None


def _make_resolve(mapping: dict[str, str]) -> Callable[[str], str | None]:
    return lambda n: mapping.get(n)


# ---------------------------------------------------------------------------
# ComputeInstanceProjector
# ---------------------------------------------------------------------------


class TestComputeInstanceProjector:
    def test_label(self):
        asset = _make_asset(AssetType.GCE_INSTANCE)
        out = ComputeInstanceProjector().project(asset, _null_resolve)
        assert out.node.label == NodeLabel.COMPUTE_INSTANCE

    def test_asset_uuid_equals_asset_id(self):
        asset = _make_asset(AssetType.GCE_INSTANCE, asset_id="deadbeef")
        out = ComputeInstanceProjector().project(asset, _null_resolve)
        assert out.node.asset_uuid == "deadbeef"

    def test_hosted_in_project_relationship(self):
        asset = _make_asset(AssetType.GCE_INSTANCE, account_id="proj-1")
        out = ComputeInstanceProjector().project(asset, _null_resolve)
        types = [r.relationship_type for r in out.relationships]
        assert RelationshipType.HOSTED_IN_PROJECT in types

    def test_hosted_in_project_target(self):
        asset = _make_asset(AssetType.GCE_INSTANCE, account_id="proj-1")
        out = ComputeInstanceProjector().project(asset, _null_resolve)
        hosted = next(r for r in out.relationships if r.relationship_type == RelationshipType.HOSTED_IN_PROJECT)
        assert hosted.target_uuid == "project:gcp:proj-1"

    def test_connected_to_subnet_when_resolved(self):
        asset = _make_asset(AssetType.GCE_INSTANCE, subnet_id="subnet-self-link")
        resolve = _make_resolve({"subnet-self-link": "subnet-uuid-123"})
        out = ComputeInstanceProjector().project(asset, resolve)
        types = [r.relationship_type for r in out.relationships]
        assert RelationshipType.CONNECTED_TO_SUBNET in types

    def test_connected_to_subnet_not_created_when_unresolved(self):
        asset = _make_asset(AssetType.GCE_INSTANCE, subnet_id="subnet-self-link")
        out = ComputeInstanceProjector().project(asset, _null_resolve)
        types = [r.relationship_type for r in out.relationships]
        assert RelationshipType.CONNECTED_TO_SUBNET not in types

    def test_uses_service_account_when_resolved(self):
        asset = _make_asset(AssetType.GCE_INSTANCE, service_account="sa@proj.iam.gserviceaccount.com")
        resolve = _make_resolve({"sa@proj.iam.gserviceaccount.com": "sa-uuid-456"})
        out = ComputeInstanceProjector().project(asset, resolve)
        types = [r.relationship_type for r in out.relationships]
        assert RelationshipType.USES_SERVICE_ACCOUNT in types

    def test_no_relationships_without_account_id(self):
        asset = _make_asset(AssetType.GCE_INSTANCE, account_id=None)
        asset = Asset(
            asset_id="x",
            provider=CloudProvider.GCP,
            asset_type=AssetType.GCE_INSTANCE,
            native_id="n1",
            account_id=None,
            state=AssetState.ACTIVE,
            metadata=AssetMetadata(),
            first_seen=_NOW,
            last_seen=_NOW,
        )
        out = ComputeInstanceProjector().project(asset, _null_resolve)
        hosted = [r for r in out.relationships if r.relationship_type == RelationshipType.HOSTED_IN_PROJECT]
        assert len(hosted) == 0


# ---------------------------------------------------------------------------
# StorageBucketProjector
# ---------------------------------------------------------------------------


class TestStorageBucketProjector:
    def test_label(self):
        asset = _make_asset(AssetType.CLOUD_STORAGE_BUCKET)
        out = StorageBucketProjector().project(asset, _null_resolve)
        assert out.node.label == NodeLabel.STORAGE_BUCKET

    def test_hosted_in_project(self):
        asset = _make_asset(AssetType.CLOUD_STORAGE_BUCKET, account_id="proj-x")
        out = StorageBucketProjector().project(asset, _null_resolve)
        assert any(r.relationship_type == RelationshipType.HOSTED_IN_PROJECT for r in out.relationships)

    def test_no_extra_relationships(self):
        asset = _make_asset(AssetType.CLOUD_STORAGE_BUCKET)
        out = StorageBucketProjector().project(asset, _null_resolve)
        assert len(out.relationships) == 1  # only HOSTED_IN_PROJECT


# ---------------------------------------------------------------------------
# CloudSQLProjector
# ---------------------------------------------------------------------------


class TestCloudSQLProjector:
    def test_label(self):
        asset = _make_asset(AssetType.CLOUD_SQL_INSTANCE)
        out = CloudSQLProjector().project(asset, _null_resolve)
        assert out.node.label == NodeLabel.CLOUD_SQL_INSTANCE

    def test_connected_to_subnet_via_vpc_id(self):
        asset = _make_asset(AssetType.CLOUD_SQL_INSTANCE, vpc_id="projects/p/global/networks/default")
        resolve = _make_resolve({"projects/p/global/networks/default": "vpc-uuid"})
        out = CloudSQLProjector().project(asset, resolve)
        assert any(r.relationship_type == RelationshipType.CONNECTED_TO_SUBNET for r in out.relationships)


# ---------------------------------------------------------------------------
# VpcProjector
# ---------------------------------------------------------------------------


class TestVpcProjector:
    def test_label(self):
        asset = _make_asset(AssetType.GCP_VPC_NETWORK)
        out = VpcProjector().project(asset, _null_resolve)
        assert out.node.label == NodeLabel.VPC_NETWORK

    def test_hosted_in_project(self):
        asset = _make_asset(AssetType.GCP_VPC_NETWORK, account_id="proj-v")
        out = VpcProjector().project(asset, _null_resolve)
        assert any(r.relationship_type == RelationshipType.HOSTED_IN_PROJECT for r in out.relationships)


# ---------------------------------------------------------------------------
# SubnetProjector
# ---------------------------------------------------------------------------


class TestSubnetProjector:
    def test_label(self):
        asset = _make_asset(AssetType.GCP_SUBNET)
        out = SubnetProjector().project(asset, _null_resolve)
        assert out.node.label == NodeLabel.SUBNET

    def test_part_of_network_when_resolved(self):
        asset = _make_asset(AssetType.GCP_SUBNET, network_id="vpc-self-link")
        resolve = _make_resolve({"vpc-self-link": "vpc-uuid-789"})
        out = SubnetProjector().project(asset, resolve)
        assert any(r.relationship_type == RelationshipType.PART_OF_NETWORK for r in out.relationships)

    def test_part_of_network_not_created_when_unresolved(self):
        asset = _make_asset(AssetType.GCP_SUBNET, network_id="vpc-self-link")
        out = SubnetProjector().project(asset, _null_resolve)
        assert not any(r.relationship_type == RelationshipType.PART_OF_NETWORK for r in out.relationships)


# ---------------------------------------------------------------------------
# FirewallRuleProjector
# ---------------------------------------------------------------------------


class TestFirewallRuleProjector:
    def test_label(self):
        asset = _make_asset(AssetType.GCP_FIREWALL_RULE)
        out = FirewallRuleProjector().project(asset, _null_resolve)
        assert out.node.label == NodeLabel.FIREWALL_RULE

    def test_has_firewall_rule_source_is_vpc(self):
        asset = _make_asset(AssetType.GCP_FIREWALL_RULE, asset_id="fw-uuid", network_id="vpc-self-link")
        resolve = _make_resolve({"vpc-self-link": "vpc-uuid"})
        out = FirewallRuleProjector().project(asset, resolve)
        fw_rels = [r for r in out.relationships if r.relationship_type == RelationshipType.HAS_FIREWALL_RULE]
        assert len(fw_rels) == 1
        assert fw_rels[0].source_uuid == "vpc-uuid"
        assert fw_rels[0].target_uuid == "fw-uuid"


# ---------------------------------------------------------------------------
# StaticIPProjector
# ---------------------------------------------------------------------------


class TestStaticIPProjector:
    def test_label(self):
        asset = _make_asset(AssetType.GCP_STATIC_IP)
        out = StaticIPProjector().project(asset, _null_resolve)
        assert out.node.label == NodeLabel.STATIC_IP_ADDRESS

    def test_hosted_in_project(self):
        asset = _make_asset(AssetType.GCP_STATIC_IP)
        out = StaticIPProjector().project(asset, _null_resolve)
        assert any(r.relationship_type == RelationshipType.HOSTED_IN_PROJECT for r in out.relationships)


# ---------------------------------------------------------------------------
# ServiceAccountProjector
# ---------------------------------------------------------------------------


class TestServiceAccountProjector:
    def test_label(self):
        asset = _make_asset(AssetType.GCP_SERVICE_ACCOUNT)
        out = ServiceAccountProjector().project(asset, _null_resolve)
        assert out.node.label == NodeLabel.SERVICE_ACCOUNT

    def test_hosted_in_project(self):
        asset = _make_asset(AssetType.GCP_SERVICE_ACCOUNT)
        out = ServiceAccountProjector().project(asset, _null_resolve)
        assert any(r.relationship_type == RelationshipType.HOSTED_IN_PROJECT for r in out.relationships)


# ---------------------------------------------------------------------------
# LoadBalancerProjector
# ---------------------------------------------------------------------------


class TestLoadBalancerProjector:
    def test_label(self):
        asset = _make_asset(AssetType.GCP_LOAD_BALANCER)
        out = LoadBalancerProjector().project(asset, _null_resolve)
        assert out.node.label == NodeLabel.LOAD_BALANCER

    def test_hosted_in_project(self):
        asset = _make_asset(AssetType.GCP_LOAD_BALANCER)
        out = LoadBalancerProjector().project(asset, _null_resolve)
        assert any(r.relationship_type == RelationshipType.HOSTED_IN_PROJECT for r in out.relationships)


# ---------------------------------------------------------------------------
# GKEClusterProjector
# ---------------------------------------------------------------------------


class TestGKEClusterProjector:
    def test_label(self):
        asset = _make_asset(AssetType.GKE_CLUSTER)
        out = GKEClusterProjector().project(asset, _null_resolve)
        assert out.node.label == NodeLabel.GKE_CLUSTER

    def test_connected_to_subnet(self):
        asset = _make_asset(AssetType.GKE_CLUSTER, subnet_id="subnet-self-link")
        resolve = _make_resolve({"subnet-self-link": "subnet-uuid"})
        out = GKEClusterProjector().project(asset, resolve)
        assert any(r.relationship_type == RelationshipType.CONNECTED_TO_SUBNET for r in out.relationships)

    def test_connected_to_subnet_skipped_without_resolution(self):
        asset = _make_asset(AssetType.GKE_CLUSTER, subnet_id="subnet-self-link")
        out = GKEClusterProjector().project(asset, _null_resolve)
        assert not any(r.relationship_type == RelationshipType.CONNECTED_TO_SUBNET for r in out.relationships)
