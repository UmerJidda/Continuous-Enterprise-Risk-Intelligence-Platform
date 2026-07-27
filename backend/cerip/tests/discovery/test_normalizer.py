"""Unit tests for ComputeInstanceNormalizer — Task 7 (normalizer)."""

from __future__ import annotations

import pytest

from cerip.discovery.gcp.models import RawComputeInstance
from cerip.discovery.gcp.normalizer import (
    ComputeInstanceNormalizer,
    _has_public_ip,
    _map_status,
)
from cerip.models.enums import AssetState, AssetType, CloudProvider
from cerip.validation.identity import generate_asset_id


def _raw(
    *,
    instance_id: str = "1234567890",
    name: str = "vm-test",
    zone: str = "us-central1-a",
    project_id: str = "my-project",
    status: str = "RUNNING",
    machine_type: str = "n1-standard-1",
    network_interfaces: list | None = None,
    labels: dict | None = None,
    tags: list | None = None,
) -> RawComputeInstance:
    return RawComputeInstance(
        instance_id=instance_id,
        name=name,
        zone=zone,
        project_id=project_id,
        status=status,
        machine_type=machine_type,
        network_interfaces=network_interfaces or [],
        labels=labels or {},
        tags=tags or [],
        raw={},
    )


class TestMapStatus:
    @pytest.mark.parametrize("gcp_status", ["RUNNING", "STAGING", "PROVISIONING", "REPAIRING"])
    def test_active_statuses(self, gcp_status: str):
        assert _map_status(gcp_status) == AssetState.ACTIVE

    @pytest.mark.parametrize(
        "gcp_status", ["TERMINATED", "DEPROVISIONING", "SUSPENDING", "SUSPENDED"]
    )
    def test_deleted_statuses(self, gcp_status: str):
        assert _map_status(gcp_status) == AssetState.DELETED

    def test_unknown_status_maps_to_unknown(self):
        assert _map_status("SOME_FUTURE_STATUS") == AssetState.UNKNOWN

    def test_case_insensitive(self):
        assert _map_status("running") == AssetState.ACTIVE
        assert _map_status("terminated") == AssetState.DELETED


class TestHasPublicIp:
    def test_no_interfaces_returns_false(self):
        assert _has_public_ip([]) is False

    def test_interface_without_access_configs_returns_false(self):
        assert _has_public_ip([{"name": "nic0"}]) is False

    def test_interface_with_access_config_no_nat_ip_returns_false(self):
        assert _has_public_ip([{"accessConfigs": [{"type": "ONE_TO_ONE_NAT"}]}]) is False

    def test_interface_with_nat_ip_returns_true(self):
        iface = {"accessConfigs": [{"type": "ONE_TO_ONE_NAT", "natIP": "34.1.2.3"}]}
        assert _has_public_ip([iface]) is True

    def test_second_interface_has_nat_ip(self):
        ifaces = [
            {"accessConfigs": []},
            {"accessConfigs": [{"natIP": "35.0.0.1"}]},
        ]
        assert _has_public_ip(ifaces) is True


class TestComputeInstanceNormalizer:
    def setup_method(self):
        self.normalizer = ComputeInstanceNormalizer()

    def test_normalize_empty_list(self):
        assert self.normalizer.normalize([]) == []

    def test_normalize_single_instance(self):
        inst = _raw()
        results = self.normalizer.normalize([inst])
        assert len(results) == 1

    def test_asset_id_is_deterministic(self):
        inst = _raw(instance_id="9876543210")
        pairs = self.normalizer.normalize([inst])
        asset_id, _ = pairs[0]
        expected = generate_asset_id(CloudProvider.GCP, AssetType.GCE_INSTANCE, "9876543210")
        assert asset_id == expected

    def test_provider_is_gcp(self):
        inst = _raw()
        _, create = self.normalizer.normalize([inst])[0]
        assert create.provider == CloudProvider.GCP

    def test_asset_type_is_gce_instance(self):
        inst = _raw()
        _, create = self.normalizer.normalize([inst])[0]
        assert create.asset_type == AssetType.GCE_INSTANCE

    def test_native_id_is_instance_id(self):
        inst = _raw(instance_id="555")
        _, create = self.normalizer.normalize([inst])[0]
        assert create.native_id == "555"

    def test_name_mapped(self):
        inst = _raw(name="my-vm")
        _, create = self.normalizer.normalize([inst])[0]
        assert create.name == "my-vm"

    def test_region_is_zone(self):
        inst = _raw(zone="europe-west1-b")
        _, create = self.normalizer.normalize([inst])[0]
        assert create.region == "europe-west1-b"

    def test_account_id_is_project_id(self):
        inst = _raw(project_id="acme-prod-123")
        _, create = self.normalizer.normalize([inst])[0]
        assert create.account_id == "acme-prod-123"

    def test_running_instance_is_active(self):
        inst = _raw(status="RUNNING")
        _, create = self.normalizer.normalize([inst])[0]
        assert create.state == AssetState.ACTIVE

    def test_terminated_instance_is_deleted(self):
        inst = _raw(status="TERMINATED")
        _, create = self.normalizer.normalize([inst])[0]
        assert create.state == AssetState.DELETED

    def test_public_ip_set_when_nat_ip_present(self):
        inst = _raw(
            network_interfaces=[
                {"accessConfigs": [{"natIP": "34.5.6.7"}]}
            ]
        )
        _, create = self.normalizer.normalize([inst])[0]
        assert create.metadata.public_ip is True

    def test_public_ip_false_when_no_nat(self):
        inst = _raw(network_interfaces=[{"accessConfigs": []}])
        _, create = self.normalizer.normalize([inst])[0]
        assert create.metadata.public_ip is False

    def test_labels_merged_into_tags(self):
        inst = _raw(labels={"env": "prod"}, tags=["http-server"])
        _, create = self.normalizer.normalize([inst])[0]
        assert create.metadata.tags.get("env") == "prod"
        assert "http-server" in create.metadata.tags

    def test_raw_payload_stored_in_metadata(self):
        inst = _raw()
        _, create = self.normalizer.normalize([inst])[0]
        assert isinstance(create.metadata.raw, dict)

    def test_instance_with_empty_id_is_skipped(self):
        good = _raw(instance_id="123")
        bad = _raw(instance_id="")
        results = self.normalizer.normalize([good, bad])
        assert len(results) == 1
        assert results[0][0] == generate_asset_id(CloudProvider.GCP, AssetType.GCE_INSTANCE, "123")

    def test_multiple_instances_all_returned(self):
        instances = [_raw(instance_id=str(i), name=f"vm-{i}") for i in range(5)]
        results = self.normalizer.normalize(instances)
        assert len(results) == 5
