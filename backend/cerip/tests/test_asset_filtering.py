"""
Regression tests for asset filtering pipeline.

These tests pin the contract that:
  1. count_by_type() returns plain str keys (not enum member str representations)
  2. list_active(asset_type=X) matches assets stored with that type
  3. count_active(asset_type=X) matches list_active for every GCP resource type
  4. URL-style string values round-trip correctly through the fake repository

Root cause that triggered these tests:
  SAEnum(AssetType, native_enum=False) coerces query results to AssetType enum
  members.  str(AssetType.GCP_FIREWALL_RULE) -> 'AssetType.GCP_FIREWALL_RULE',
  NOT 'gcp_firewall_rule'.  Jinja2 {{ type_key }} calls str() on the key so
  dashboard links became /assets?asset_type=AssetType.GCP_FIREWALL_RULE -> 0 results.
  Fix: .value normalization in count_by_type, count_by_provider, count_by_region.
"""

from __future__ import annotations

import pytest

from cerip.models.enums import AssetType, CloudProvider
from cerip.tests.fakes import (
    FakeAssetHistoryRepository,
    FakeAssetRepository,
    FakeDiscoveryRunRepository,
)
from cerip.inventory.service import InventoryService


ALL_GCP_TYPES = [
    ("gce_instance",         AssetType.GCE_INSTANCE),
    ("cloud_storage_bucket", AssetType.CLOUD_STORAGE_BUCKET),
    ("cloud_sql_instance",   AssetType.CLOUD_SQL_INSTANCE),
    ("gcp_vpc_network",      AssetType.GCP_VPC_NETWORK),
    ("gcp_subnet",           AssetType.GCP_SUBNET),
    ("gcp_firewall_rule",    AssetType.GCP_FIREWALL_RULE),
    ("gcp_static_ip",        AssetType.GCP_STATIC_IP),
    ("gcp_service_account",  AssetType.GCP_SERVICE_ACCOUNT),
    ("gke_cluster",          AssetType.GKE_CLUSTER),
    ("gcp_load_balancer",    AssetType.GCP_LOAD_BALANCER),
]


def _make_svc() -> InventoryService:
    return InventoryService(
        FakeAssetRepository(),
        FakeAssetHistoryRepository(),
        FakeDiscoveryRunRepository(),
    )


def _populate(svc: InventoryService, asset_type: AssetType, n: int = 2) -> None:
    """Insert n assets of the given type."""
    for i in range(n):
        svc.process_asset(
            provider="gcp",
            asset_type=asset_type.value,
            native_id=f"{asset_type.value}-{i}",
            name=f"{asset_type.value} test {i}",
            region="us-central1",
            account_id="test-project",
            metadata={},
        )


class TestCountByTypeKeysArePlainStrings:
    """count_by_type() must return plain string keys, not enum member objects."""

    def test_keys_are_plain_strings(self):
        svc = _make_svc()
        _populate(svc, AssetType.GCE_INSTANCE, 3)
        counts = svc.count_assets_by_type()
        for key in counts:
            # str(AssetType.GCE_INSTANCE) == 'AssetType.GCE_INSTANCE', not 'gce_instance'
            # A valid key must equal the .value string exactly
            assert key == AssetType(key).value, (
                f"count_by_type key {key!r} is not the canonical .value string; "
                "Jinja2 {{ type_key }} would render it as the enum repr"
            )

    def test_all_gcp_types_return_value_keys(self):
        svc = _make_svc()
        for value_str, enum_member in ALL_GCP_TYPES:
            _populate(svc, enum_member, 1)
        counts = svc.count_assets_by_type()
        for value_str, enum_member in ALL_GCP_TYPES:
            assert value_str in counts, (
                f"count_by_type missing key {value_str!r}; "
                f"got keys: {list(counts.keys())}"
            )


class TestCountByProviderKeysArePlainStrings:
    def test_provider_keys_are_plain_strings(self):
        svc = _make_svc()
        _populate(svc, AssetType.GCE_INSTANCE)
        counts = svc.count_assets_by_provider()
        for key in counts:
            assert key == CloudProvider(key).value


class TestFilteringRoundTrip:
    """list_active(asset_type=X) must return assets stored with that X for every GCP type."""

    @pytest.mark.parametrize("value_str, enum_member", ALL_GCP_TYPES)
    def test_list_active_filters_by_value_string(self, value_str, enum_member):
        svc = _make_svc()
        _populate(svc, enum_member, 2)
        # Other type inserted to prove filtering exclusion
        _populate(svc, AssetType.GCE_INSTANCE if enum_member != AssetType.GCE_INSTANCE else AssetType.GCP_SUBNET, 3)

        results = svc.list_assets(asset_type=value_str)
        assert len(results) == 2, (
            f"list_assets(asset_type={value_str!r}) returned {len(results)} assets, "
            f"expected 2"
        )
        for asset in results:
            assert asset.asset_type == enum_member

    @pytest.mark.parametrize("value_str, enum_member", ALL_GCP_TYPES)
    def test_count_active_matches_list_active(self, value_str, enum_member):
        svc = _make_svc()
        _populate(svc, enum_member, 3)

        count = svc.count_assets(asset_type=value_str)
        listed = svc.list_assets(asset_type=value_str)
        assert count == len(listed) == 3

    def test_invalid_asset_type_returns_empty_without_error(self):
        svc = _make_svc()
        _populate(svc, AssetType.GCE_INSTANCE, 2)
        # URL parameter that could never match a real type
        results = svc.list_assets(asset_type="AssetType.GCE_INSTANCE")
        assert results == []

    def test_invalid_asset_type_count_zero(self):
        svc = _make_svc()
        _populate(svc, AssetType.GCE_INSTANCE, 2)
        count = svc.count_assets(asset_type="AssetType.GCE_INSTANCE")
        assert count == 0


class TestDashboardAssetBreakdownLinkValues:
    """Asset Breakdown chips use count_by_type keys as URL params.
    The keys must equal the canonical .value strings so URLs round-trip."""

    def test_breakdown_chip_links_produce_filter_results(self):
        svc = _make_svc()
        for _, enum_member in ALL_GCP_TYPES:
            _populate(svc, enum_member, 1)

        counts = svc.count_assets_by_type()
        for type_key in counts:
            # Simulate Jinja2: {{ type_key }} renders as str(type_key)
            url_param = str(type_key)
            # Must match the .value of a known AssetType
            try:
                matched = AssetType(url_param)
            except ValueError:
                pytest.fail(
                    f"count_by_type key {type_key!r} renders to {url_param!r} in Jinja2, "
                    "which is not a valid AssetType value — links would produce 0 results"
                )
            results = svc.list_assets(asset_type=url_param)
            assert len(results) >= 1, (
                f"Dashboard chip /assets?asset_type={url_param} returns 0 results"
            )


class TestProviderFilterWithAssetType:
    """Combining provider + asset_type filters must both work."""

    def test_provider_and_type_combined(self):
        svc = _make_svc()
        _populate(svc, AssetType.GCE_INSTANCE, 2)
        results = svc.list_assets(provider="gcp", asset_type="gce_instance")
        assert len(results) == 2

    def test_wrong_provider_returns_empty(self):
        svc = _make_svc()
        _populate(svc, AssetType.GCE_INSTANCE, 2)
        results = svc.list_assets(provider="aws", asset_type="gce_instance")
        assert results == []
