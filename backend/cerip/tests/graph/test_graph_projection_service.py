"""Unit tests for GraphProjectionService using fakes."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

import pytest

from cerip.graph.application.services.graph_projection_service import (
    GraphProjectionService,
    ProjectionSummary,
)
from cerip.graph.domain.enums.relationship_type import RelationshipType
from cerip.graph.domain.models.graph_node import GraphNode
from cerip.graph.domain.models.graph_relationship import GraphRelationship
from cerip.models.asset import Asset, AssetMetadata
from cerip.models.enums import AssetState, AssetType, ChangeType, CloudProvider

_NOW = datetime(2024, 1, 1, tzinfo=timezone.utc)


# ---------------------------------------------------------------------------
# Fakes
# ---------------------------------------------------------------------------


class FakeGraphRepository:
    def __init__(self, existing_uuids: set[str] | None = None) -> None:
        self.nodes: dict[str, GraphNode] = {}
        self.relationships: list[GraphRelationship] = []
        self._existing_uuids = existing_uuids or set()
        self.deleted_uuids: list[str] = []

    def upsert_node(self, node: GraphNode) -> None:
        self.nodes[node.asset_uuid] = node

    def delete_node(self, asset_uuid: str) -> None:
        self.nodes.pop(asset_uuid, None)
        self.deleted_uuids.append(asset_uuid)

    def upsert_relationship(self, rel: GraphRelationship) -> None:
        self.relationships.append(rel)

    def delete_relationship(self, source_uuid, target_uuid, rel_type) -> None:
        pass

    def get_node_uuids_for_project(self, project_id: str) -> set[str]:
        return self._existing_uuids.copy()

    def node_exists(self, asset_uuid: str) -> bool:
        return asset_uuid in self.nodes

    def get_node_count(self) -> int:
        return len(self.nodes)

    def get_relationship_count(self) -> int:
        return len(self.relationships)

    def get_label_counts(self) -> dict[str, int]:
        return {}

    def get_relationship_type_counts(self) -> dict[str, int]:
        return {}

    def health_check(self) -> bool:
        return True

    def setup_constraints_and_indexes(self) -> None:
        pass


class FakeAssetRepository:
    def __init__(self, assets: list[Asset] | None = None) -> None:
        self._assets = assets or []

    def upsert(self, asset_id, provider, asset_type, native_id, name, region, account_id, metadata_json):
        raise NotImplementedError

    def get_by_id(self, asset_id: str) -> Asset | None:
        return next((a for a in self._assets if a.asset_id == asset_id), None)

    def mark_deleted(self, asset_id: str) -> Asset | None:
        return None

    def list_active(
        self,
        provider=None,
        asset_type=None,
        account_id=None,
        limit=100,
        offset=0,
    ) -> list[Asset]:
        result = self._assets
        if account_id:
            result = [a for a in result if a.account_id == account_id]
        return result[offset: offset + limit]

    def search(self, query, limit=20, offset=0):
        return []

    def count_active(self, provider=None, asset_type=None, account_id=None) -> int:
        return len(self._assets)

    def count_by_type(self):
        return {}

    def count_by_provider(self):
        return {}

    def count_by_region(self):
        return {}

    def count_public_assets(self) -> int:
        return 0

    def list_distinct_regions(self) -> list[str]:
        return []


def _asset(
    asset_id: str = "asset-1",
    asset_type: AssetType = AssetType.GCE_INSTANCE,
    native_id: str = "native-1",
    account_id: str = "proj-1",
) -> Asset:
    return Asset(
        asset_id=asset_id,
        provider=CloudProvider.GCP,
        asset_type=asset_type,
        native_id=native_id,
        name="test",
        region="us-central1",
        account_id=account_id,
        state=AssetState.ACTIVE,
        metadata=AssetMetadata(),
        first_seen=_NOW,
        last_seen=_NOW,
    )


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------


def test_project_account_creates_nodes():
    assets = [_asset("a1"), _asset("a2", native_id="native-2")]
    graph_repo = FakeGraphRepository()
    asset_repo = FakeAssetRepository(assets)
    svc = GraphProjectionService(graph_repo=graph_repo, asset_repo=asset_repo)

    summary = svc.project_account("proj-1")

    assert summary.assets_total == 2
    assert summary.nodes_created == 2
    assert summary.nodes_updated == 0
    assert len(summary.errors) == 0


def test_project_account_project_node_created():
    assets = [_asset()]
    graph_repo = FakeGraphRepository()
    asset_repo = FakeAssetRepository(assets)
    svc = GraphProjectionService(graph_repo=graph_repo, asset_repo=asset_repo)

    svc.project_account("proj-1")

    assert "project:gcp:proj-1" in graph_repo.nodes


def test_project_account_updates_existing_node():
    assets = [_asset("a1")]
    graph_repo = FakeGraphRepository()
    graph_repo.nodes["a1"] = assets[0]  # pre-populate so node_exists returns True
    # Re-project — existing node should be updated, not created
    asset_repo = FakeAssetRepository(assets)
    svc = GraphProjectionService(graph_repo=graph_repo, asset_repo=asset_repo)

    # node_exists returns True for a1 since it's already in nodes
    summary = svc.project_account("proj-1")
    assert summary.nodes_updated == 1
    assert summary.nodes_created == 0


def test_stale_nodes_deleted():
    assets = [_asset("a1")]
    # Neo4j has a1 and stale-uuid but PostgreSQL only has a1
    stale_uuid = "stale-node-uuid"
    graph_repo = FakeGraphRepository(existing_uuids={"a1", stale_uuid})
    asset_repo = FakeAssetRepository(assets)
    svc = GraphProjectionService(graph_repo=graph_repo, asset_repo=asset_repo)

    summary = svc.project_account("proj-1")

    assert stale_uuid in graph_repo.deleted_uuids
    assert summary.nodes_deleted == 1


def test_empty_account_returns_empty_summary():
    graph_repo = FakeGraphRepository()
    asset_repo = FakeAssetRepository([])
    svc = GraphProjectionService(graph_repo=graph_repo, asset_repo=asset_repo)

    summary = svc.project_account("proj-empty")

    assert summary.assets_total == 0
    assert summary.nodes_created == 0
    assert len(summary.errors) == 0


def test_projection_errors_collected_not_raised():
    """A projector that raises should not abort the entire projection."""
    asset = _asset("a1", asset_type=AssetType.GCE_INSTANCE)

    class BoomGraph(FakeGraphRepository):
        def upsert_node(self, node):
            if node.asset_uuid == "a1":
                raise RuntimeError("boom")
            super().upsert_node(node)

    graph_repo = BoomGraph()
    asset_repo = FakeAssetRepository([asset])
    svc = GraphProjectionService(graph_repo=graph_repo, asset_repo=asset_repo)

    summary = svc.project_account("proj-1")

    assert len(summary.errors) == 1
    assert "boom" in summary.errors[0]


def test_relationships_upserted():
    asset = _asset("a1", asset_type=AssetType.GCE_INSTANCE)
    graph_repo = FakeGraphRepository()
    asset_repo = FakeAssetRepository([asset])
    svc = GraphProjectionService(graph_repo=graph_repo, asset_repo=asset_repo)

    summary = svc.project_account("proj-1")

    # At minimum a HOSTED_IN_PROJECT relationship for the compute instance
    assert summary.relationships_upserted >= 1


# ---------------------------------------------------------------------------
# Regression tests — relationship resolution via self-link lookup
# ---------------------------------------------------------------------------
# GCP cross-resource references (subnet_id, network_id) are stored as self-links
# (full resource URLs), NOT numeric IDs. The asset_lookup must include self-links
# extracted from metadata.raw["selfLink"] so resolve() can match them.


def _make_subnet(
    asset_id: str,
    native_id: str,
    self_link: str,
    network_self_link: str,
    account_id: str = "proj-1",
) -> Asset:
    return Asset(
        asset_id=asset_id,
        provider=CloudProvider.GCP,
        asset_type=AssetType.GCP_SUBNET,
        native_id=native_id,
        name="subnet",
        region="us-central1",
        account_id=account_id,
        state=AssetState.ACTIVE,
        metadata=AssetMetadata(
            raw={"selfLink": self_link},
            network_id=network_self_link,
        ),
        first_seen=_NOW,
        last_seen=_NOW,
    )


def _make_vpc(
    asset_id: str,
    native_id: str,
    self_link: str,
    account_id: str = "proj-1",
) -> Asset:
    return Asset(
        asset_id=asset_id,
        provider=CloudProvider.GCP,
        asset_type=AssetType.GCP_VPC_NETWORK,
        native_id=native_id,
        name="vpc",
        region=None,
        account_id=account_id,
        state=AssetState.ACTIVE,
        metadata=AssetMetadata(raw={"selfLink": self_link}),
        first_seen=_NOW,
        last_seen=_NOW,
    )


def _make_vm_with_subnet(
    asset_id: str,
    subnet_self_link: str,
    vm_self_link: str | None = None,
    account_id: str = "proj-1",
) -> Asset:
    raw = {}
    if vm_self_link:
        raw["selfLink"] = vm_self_link
    return Asset(
        asset_id=asset_id,
        provider=CloudProvider.GCP,
        asset_type=AssetType.GCE_INSTANCE,
        native_id=f"vm-native-{asset_id}",
        name="vm",
        region="us-central1",
        account_id=account_id,
        state=AssetState.ACTIVE,
        metadata=AssetMetadata(raw=raw, subnet_id=subnet_self_link),
        first_seen=_NOW,
        last_seen=_NOW,
    )


def _make_firewall(
    asset_id: str,
    native_id: str,
    network_self_link: str,
    account_id: str = "proj-1",
) -> Asset:
    return Asset(
        asset_id=asset_id,
        provider=CloudProvider.GCP,
        asset_type=AssetType.GCP_FIREWALL_RULE,
        native_id=native_id,
        name="fw",
        region=None,
        account_id=account_id,
        state=AssetState.ACTIVE,
        metadata=AssetMetadata(raw={}, network_id=network_self_link),
        first_seen=_NOW,
        last_seen=_NOW,
    )


def _make_static_ip(
    asset_id: str,
    native_id: str,
    ip_address: str,
    users: list[str] | None = None,
    account_id: str = "proj-1",
) -> Asset:
    return Asset(
        asset_id=asset_id,
        provider=CloudProvider.GCP,
        asset_type=AssetType.GCP_STATIC_IP,
        native_id=native_id,
        name="static-ip",
        region="us-central1",
        account_id=account_id,
        state=AssetState.ACTIVE,
        metadata=AssetMetadata(raw={"address": ip_address, "users": users or []}),
        first_seen=_NOW,
        last_seen=_NOW,
    )


def _rels_of_type(graph_repo: FakeGraphRepository, rel_type: RelationshipType) -> list[GraphRelationship]:
    return [r for r in graph_repo.relationships if r.relationship_type == rel_type]


def _run(assets: list[Asset]) -> FakeGraphRepository:
    graph_repo = FakeGraphRepository()
    svc = GraphProjectionService(graph_repo=graph_repo, asset_repo=FakeAssetRepository(assets))
    svc.project_account("proj-1")
    return graph_repo


# --- CONNECTED_TO_SUBNET ---

def test_connected_to_subnet_resolved_via_self_link():
    """VM → Subnet via self-link: subnet native_id is numeric but VM stores the self-link."""
    subnet_self_link = "https://compute.googleapis.com/compute/v1/projects/proj-1/regions/us-central1/subnetworks/my-sub"
    subnet = _make_subnet("subnet-id", "123456789", subnet_self_link, network_self_link="")
    vm = _make_vm_with_subnet("vm-id", subnet_self_link=subnet_self_link)

    graph_repo = _run([vm, subnet])

    rels = _rels_of_type(graph_repo, RelationshipType.CONNECTED_TO_SUBNET)
    assert len(rels) == 1
    assert rels[0].source_uuid == "vm-id"
    assert rels[0].target_uuid == "subnet-id"


def test_connected_to_subnet_not_emitted_when_subnet_missing():
    """No subnet asset in inventory → CONNECTED_TO_SUBNET is silently skipped."""
    vm = _make_vm_with_subnet("vm-id", subnet_self_link="https://compute.../subnetworks/ghost")

    graph_repo = _run([vm])

    assert _rels_of_type(graph_repo, RelationshipType.CONNECTED_TO_SUBNET) == []


# --- PART_OF_NETWORK ---

def test_part_of_network_resolved_via_self_link():
    """Subnet → VPC via self-link: VPC native_id is numeric but subnet stores the self-link."""
    vpc_self_link = "https://compute.googleapis.com/compute/v1/projects/proj-1/global/networks/default"
    vpc = _make_vpc("vpc-id", "987654321", vpc_self_link)
    subnet = _make_subnet("subnet-id", "111222333", "https://...subnetworks/my-sub", network_self_link=vpc_self_link)

    graph_repo = _run([vpc, subnet])

    rels = _rels_of_type(graph_repo, RelationshipType.PART_OF_NETWORK)
    assert len(rels) == 1
    assert rels[0].source_uuid == "subnet-id"
    assert rels[0].target_uuid == "vpc-id"


def test_part_of_network_not_emitted_when_vpc_missing():
    """No VPC asset in inventory → PART_OF_NETWORK is silently skipped."""
    subnet = _make_subnet("subnet-id", "111222333", "https://...subnetworks/my-sub", network_self_link="https://...networks/ghost")

    graph_repo = _run([subnet])

    assert _rels_of_type(graph_repo, RelationshipType.PART_OF_NETWORK) == []


# --- HAS_FIREWALL_RULE ---

def test_has_firewall_rule_resolved_via_self_link():
    """VPC → FirewallRule via self-link: firewall stores VPC self-link in network_id."""
    vpc_self_link = "https://compute.googleapis.com/compute/v1/projects/proj-1/global/networks/default"
    vpc = _make_vpc("vpc-id", "987654321", vpc_self_link)
    fw = _make_firewall("fw-id", "fw-numeric-id", network_self_link=vpc_self_link)

    graph_repo = _run([vpc, fw])

    rels = _rels_of_type(graph_repo, RelationshipType.HAS_FIREWALL_RULE)
    assert len(rels) == 1
    assert rels[0].source_uuid == "vpc-id"   # VPC is the source
    assert rels[0].target_uuid == "fw-id"    # FirewallRule is the target


def test_has_firewall_rule_not_emitted_when_vpc_missing():
    """No VPC asset → HAS_FIREWALL_RULE silently skipped."""
    fw = _make_firewall("fw-id", "fw-numeric", network_self_link="https://...networks/ghost")

    graph_repo = _run([fw])

    assert _rels_of_type(graph_repo, RelationshipType.HAS_FIREWALL_RULE) == []


# --- USES_STATIC_IP ---

def test_uses_static_ip_via_users_field():
    """VM → StaticIPAddress via static IP's users field (self-link of VM)."""
    vm_self_link = "https://compute.googleapis.com/compute/v1/projects/proj-1/zones/us-central1-a/instances/my-vm"
    static_ip = _make_static_ip("ip-id", "ip-numeric", "34.1.2.3", users=[vm_self_link])
    vm = _make_vm_with_subnet("vm-id", subnet_self_link="", vm_self_link=vm_self_link)

    graph_repo = _run([vm, static_ip])

    rels = _rels_of_type(graph_repo, RelationshipType.USES_STATIC_IP)
    assert len(rels) == 1
    assert rels[0].source_uuid == "vm-id"
    assert rels[0].target_uuid == "ip-id"


def test_uses_static_ip_not_emitted_when_user_not_in_inventory():
    """Static IP users list contains a self-link not in inventory → silently skipped."""
    static_ip = _make_static_ip("ip-id", "ip-numeric", "34.1.2.3", users=["https://...instances/ghost-vm"])

    graph_repo = _run([static_ip])

    assert _rels_of_type(graph_repo, RelationshipType.USES_STATIC_IP) == []


def test_uses_static_ip_empty_users_field():
    """Static IP with no users → no USES_STATIC_IP relationships emitted."""
    static_ip = _make_static_ip("ip-id", "ip-numeric", "34.1.2.3", users=[])

    graph_repo = _run([static_ip])

    assert _rels_of_type(graph_repo, RelationshipType.USES_STATIC_IP) == []
