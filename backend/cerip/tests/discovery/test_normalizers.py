"""Unit tests for GCP multi-resource normalizers (v0.6.0)."""

from __future__ import annotations

import pytest

from cerip.discovery.gcp.models import (
    RawCloudSQLInstance,
    RawGKECluster,
    RawLoadBalancer,
    RawServiceAccount,
    RawStorageBucket,
    RawSubnet,
    RawVPCNetwork,
)
from cerip.discovery.gcp.normalizers import (
    CloudSQLNormalizer,
    GKEClusterNormalizer,
    LoadBalancerNormalizer,
    ServiceAccountNormalizer,
    StorageBucketNormalizer,
    SubnetNormalizer,
    VPCNetworkNormalizer,
)
from cerip.models.enums import AssetState, AssetType, CloudProvider
from cerip.validation.identity import generate_asset_id


# ---------------------------------------------------------------------------
# StorageBucketNormalizer
# ---------------------------------------------------------------------------


class TestStorageBucketNormalizer:
    def setup_method(self):
        self.normalizer = StorageBucketNormalizer()

    def _raw_bucket(self, **kwargs):
        defaults = dict(
            bucket_id="my-bucket",
            name="my-bucket",
            project_id="my-project",
            location="US-EAST1",
            storage_class="STANDARD",
            public_access=False,
            labels={},
            raw={},
        )
        defaults.update(kwargs)
        return RawStorageBucket(**defaults)

    def test_returns_correct_asset_type(self):
        bucket = self._raw_bucket()
        results = self.normalizer.normalize([bucket])
        assert len(results) == 1
        _, create = results[0]
        assert create.asset_type == AssetType.CLOUD_STORAGE_BUCKET

    def test_native_id_is_bucket_id(self):
        bucket = self._raw_bucket(bucket_id="unique-bucket-name")
        _, create = self.normalizer.normalize([bucket])[0]
        assert create.native_id == "unique-bucket-name"

    def test_asset_id_is_deterministic(self):
        bucket = self._raw_bucket(bucket_id="test-bucket")
        asset_id, _ = self.normalizer.normalize([bucket])[0]
        expected = generate_asset_id(CloudProvider.GCP, AssetType.CLOUD_STORAGE_BUCKET, "test-bucket")
        assert asset_id == expected

    def test_provider_is_gcp(self):
        bucket = self._raw_bucket()
        _, create = self.normalizer.normalize([bucket])[0]
        assert create.provider == CloudProvider.GCP

    def test_state_is_always_active(self):
        bucket = self._raw_bucket()
        _, create = self.normalizer.normalize([bucket])[0]
        assert create.state == AssetState.ACTIVE

    def test_region_is_location_lowercased(self):
        bucket = self._raw_bucket(location="US-EAST1")
        _, create = self.normalizer.normalize([bucket])[0]
        assert create.region == "us-east1"

    def test_account_id_is_project_id(self):
        bucket = self._raw_bucket(project_id="acme-prod")
        _, create = self.normalizer.normalize([bucket])[0]
        assert create.account_id == "acme-prod"

    def test_public_access_stored_in_metadata(self):
        bucket = self._raw_bucket(public_access=True)
        _, create = self.normalizer.normalize([bucket])[0]
        assert create.metadata.public_access is True

    def test_public_ip_is_false(self):
        bucket = self._raw_bucket()
        _, create = self.normalizer.normalize([bucket])[0]
        assert create.metadata.public_ip is False

    def test_labels_stored_as_tags(self):
        bucket = self._raw_bucket(labels={"env": "prod"})
        _, create = self.normalizer.normalize([bucket])[0]
        assert create.metadata.tags.get("env") == "prod"

    def test_storage_class_in_raw(self):
        bucket = self._raw_bucket(storage_class="COLDLINE")
        _, create = self.normalizer.normalize([bucket])[0]
        assert create.metadata.raw.get("storage_class") == "COLDLINE"

    def test_empty_bucket_id_skipped(self):
        bucket = self._raw_bucket(bucket_id="")
        results = self.normalizer.normalize([bucket])
        assert results == []

    def test_normalize_empty_list(self):
        assert self.normalizer.normalize([]) == []


# ---------------------------------------------------------------------------
# CloudSQLNormalizer
# ---------------------------------------------------------------------------


class TestCloudSQLNormalizer:
    def setup_method(self):
        self.normalizer = CloudSQLNormalizer()

    def _raw_sql(self, **kwargs):
        defaults = dict(
            instance_id="my-db",
            name="my-db",
            project_id="my-project",
            region="us-central1",
            database_version="POSTGRES_14",
            tier="db-f1-micro",
            state="RUNNABLE",
            public_ip=False,
            backup_enabled=True,
            labels={},
            raw={},
        )
        defaults.update(kwargs)
        return RawCloudSQLInstance(**defaults)

    def test_asset_type_is_cloud_sql_instance(self):
        sql = self._raw_sql()
        _, create = self.normalizer.normalize([sql])[0]
        assert create.asset_type == AssetType.CLOUD_SQL_INSTANCE

    def test_runnable_maps_to_active(self):
        sql = self._raw_sql(state="RUNNABLE")
        _, create = self.normalizer.normalize([sql])[0]
        assert create.state == AssetState.ACTIVE

    def test_suspended_maps_to_deleted(self):
        sql = self._raw_sql(state="SUSPENDED")
        _, create = self.normalizer.normalize([sql])[0]
        assert create.state == AssetState.DELETED

    def test_unknown_state_maps_to_unknown(self):
        sql = self._raw_sql(state="MAINTENANCE")
        _, create = self.normalizer.normalize([sql])[0]
        assert create.state == AssetState.UNKNOWN

    def test_public_ip_stored_in_metadata(self):
        sql = self._raw_sql(public_ip=True)
        _, create = self.normalizer.normalize([sql])[0]
        assert create.metadata.public_ip is True

    def test_database_version_in_raw(self):
        sql = self._raw_sql(database_version="MYSQL_8_0")
        _, create = self.normalizer.normalize([sql])[0]
        assert create.metadata.raw.get("database_version") == "MYSQL_8_0"

    def test_backup_enabled_in_raw(self):
        sql = self._raw_sql(backup_enabled=True)
        _, create = self.normalizer.normalize([sql])[0]
        assert create.metadata.raw.get("backup_enabled") is True

    def test_native_id_is_instance_id(self):
        sql = self._raw_sql(instance_id="prod-db-1")
        _, create = self.normalizer.normalize([sql])[0]
        assert create.native_id == "prod-db-1"

    def test_empty_instance_id_skipped(self):
        sql = self._raw_sql(instance_id="")
        assert self.normalizer.normalize([sql]) == []


# ---------------------------------------------------------------------------
# VPCNetworkNormalizer
# ---------------------------------------------------------------------------


class TestVPCNetworkNormalizer:
    def setup_method(self):
        self.normalizer = VPCNetworkNormalizer()

    def _raw_vpc(self, **kwargs):
        defaults = dict(
            network_id="123456789",
            name="my-vpc",
            project_id="my-project",
            auto_create_subnetworks=True,
            routing_mode="REGIONAL",
            raw={},
        )
        defaults.update(kwargs)
        return RawVPCNetwork(**defaults)

    def test_asset_type_is_gcp_vpc_network(self):
        vpc = self._raw_vpc()
        _, create = self.normalizer.normalize([vpc])[0]
        assert create.asset_type == AssetType.GCP_VPC_NETWORK

    def test_region_is_none(self):
        vpc = self._raw_vpc()
        _, create = self.normalizer.normalize([vpc])[0]
        assert create.region is None

    def test_state_is_active(self):
        vpc = self._raw_vpc()
        _, create = self.normalizer.normalize([vpc])[0]
        assert create.state == AssetState.ACTIVE

    def test_native_id_is_network_id(self):
        vpc = self._raw_vpc(network_id="987654321")
        _, create = self.normalizer.normalize([vpc])[0]
        assert create.native_id == "987654321"

    def test_auto_create_subnetworks_in_raw(self):
        vpc = self._raw_vpc(auto_create_subnetworks=False)
        _, create = self.normalizer.normalize([vpc])[0]
        assert create.metadata.raw.get("auto_create_subnetworks") is False

    def test_routing_mode_in_raw(self):
        vpc = self._raw_vpc(routing_mode="GLOBAL")
        _, create = self.normalizer.normalize([vpc])[0]
        assert create.metadata.raw.get("routing_mode") == "GLOBAL"

    def test_empty_network_id_skipped(self):
        vpc = self._raw_vpc(network_id="")
        assert self.normalizer.normalize([vpc]) == []


# ---------------------------------------------------------------------------
# SubnetNormalizer
# ---------------------------------------------------------------------------


class TestSubnetNormalizer:
    def setup_method(self):
        self.normalizer = SubnetNormalizer()

    def _raw_subnet(self, **kwargs):
        defaults = dict(
            subnet_id="111222333",
            name="my-subnet",
            project_id="my-project",
            region="us-central1",
            ip_cidr_range="10.128.0.0/20",
            network="https://www.googleapis.com/compute/v1/projects/my-project/global/networks/my-vpc",
            private_ip_google_access=True,
            raw={},
        )
        defaults.update(kwargs)
        return RawSubnet(**defaults)

    def test_asset_type_is_gcp_subnet(self):
        subnet = self._raw_subnet()
        _, create = self.normalizer.normalize([subnet])[0]
        assert create.asset_type == AssetType.GCP_SUBNET

    def test_region_is_set(self):
        subnet = self._raw_subnet(region="europe-west1")
        _, create = self.normalizer.normalize([subnet])[0]
        assert create.region == "europe-west1"

    def test_network_url_in_raw(self):
        subnet = self._raw_subnet()
        _, create = self.normalizer.normalize([subnet])[0]
        assert "network" in create.metadata.raw

    def test_ip_cidr_range_in_raw(self):
        subnet = self._raw_subnet(ip_cidr_range="192.168.0.0/24")
        _, create = self.normalizer.normalize([subnet])[0]
        assert create.metadata.raw.get("ip_cidr_range") == "192.168.0.0/24"


# ---------------------------------------------------------------------------
# GKEClusterNormalizer
# ---------------------------------------------------------------------------


class TestGKEClusterNormalizer:
    def setup_method(self):
        self.normalizer = GKEClusterNormalizer()

    def _raw_gke(self, **kwargs):
        defaults = dict(
            cluster_id="cluster-123",
            name="my-cluster",
            project_id="my-project",
            location="us-central1",
            status="RUNNING",
            node_count=3,
            master_version="1.27.5-gke.200",
            autopilot=False,
            private_cluster=False,
            raw={},
        )
        defaults.update(kwargs)
        return RawGKECluster(**defaults)

    def test_asset_type_is_gke_cluster(self):
        cluster = self._raw_gke()
        _, create = self.normalizer.normalize([cluster])[0]
        assert create.asset_type == AssetType.GKE_CLUSTER

    def test_running_maps_to_active(self):
        cluster = self._raw_gke(status="RUNNING")
        _, create = self.normalizer.normalize([cluster])[0]
        assert create.state == AssetState.ACTIVE

    def test_stopping_maps_to_deleted(self):
        cluster = self._raw_gke(status="STOPPING")
        _, create = self.normalizer.normalize([cluster])[0]
        assert create.state == AssetState.DELETED

    def test_degraded_maps_to_deleted(self):
        cluster = self._raw_gke(status="DEGRADED")
        _, create = self.normalizer.normalize([cluster])[0]
        assert create.state == AssetState.DELETED

    def test_provisioning_maps_to_unknown(self):
        cluster = self._raw_gke(status="PROVISIONING")
        _, create = self.normalizer.normalize([cluster])[0]
        assert create.state == AssetState.UNKNOWN

    def test_public_ip_true_when_private_cluster_false(self):
        cluster = self._raw_gke(private_cluster=False)
        _, create = self.normalizer.normalize([cluster])[0]
        assert create.metadata.public_ip is True

    def test_public_ip_false_when_private_cluster_true(self):
        cluster = self._raw_gke(private_cluster=True)
        _, create = self.normalizer.normalize([cluster])[0]
        assert create.metadata.public_ip is False

    def test_node_count_in_raw(self):
        cluster = self._raw_gke(node_count=5)
        _, create = self.normalizer.normalize([cluster])[0]
        assert create.metadata.raw.get("node_count") == 5

    def test_autopilot_in_raw(self):
        cluster = self._raw_gke(autopilot=True)
        _, create = self.normalizer.normalize([cluster])[0]
        assert create.metadata.raw.get("autopilot") is True

    def test_location_is_region(self):
        cluster = self._raw_gke(location="europe-west1-b")
        _, create = self.normalizer.normalize([cluster])[0]
        assert create.region == "europe-west1-b"

    def test_empty_cluster_id_skipped(self):
        cluster = self._raw_gke(cluster_id="")
        assert self.normalizer.normalize([cluster]) == []


# ---------------------------------------------------------------------------
# ServiceAccountNormalizer
# ---------------------------------------------------------------------------


class TestServiceAccountNormalizer:
    def setup_method(self):
        self.normalizer = ServiceAccountNormalizer()

    def _raw_sa(self, **kwargs):
        defaults = dict(
            unique_id="111222333444",
            email="my-sa@my-project.iam.gserviceaccount.com",
            display_name="My Service Account",
            project_id="my-project",
            disabled=False,
            raw={},
        )
        defaults.update(kwargs)
        return RawServiceAccount(**defaults)

    def test_asset_type_is_gcp_service_account(self):
        sa = self._raw_sa()
        _, create = self.normalizer.normalize([sa])[0]
        assert create.asset_type == AssetType.GCP_SERVICE_ACCOUNT

    def test_enabled_sa_maps_to_active(self):
        sa = self._raw_sa(disabled=False)
        _, create = self.normalizer.normalize([sa])[0]
        assert create.state == AssetState.ACTIVE

    def test_disabled_sa_maps_to_deleted(self):
        sa = self._raw_sa(disabled=True)
        _, create = self.normalizer.normalize([sa])[0]
        assert create.state == AssetState.DELETED

    def test_native_id_is_unique_id(self):
        sa = self._raw_sa(unique_id="999888777")
        _, create = self.normalizer.normalize([sa])[0]
        assert create.native_id == "999888777"

    def test_name_is_email(self):
        sa = self._raw_sa(email="svc@project.iam.gserviceaccount.com")
        _, create = self.normalizer.normalize([sa])[0]
        assert create.name == "svc@project.iam.gserviceaccount.com"

    def test_region_is_none(self):
        sa = self._raw_sa()
        _, create = self.normalizer.normalize([sa])[0]
        assert create.region is None

    def test_email_in_raw(self):
        sa = self._raw_sa(email="test@project.iam.gserviceaccount.com")
        _, create = self.normalizer.normalize([sa])[0]
        assert create.metadata.raw.get("email") == "test@project.iam.gserviceaccount.com"

    def test_disabled_flag_in_raw(self):
        sa = self._raw_sa(disabled=True)
        _, create = self.normalizer.normalize([sa])[0]
        assert create.metadata.raw.get("disabled") is True

    def test_empty_unique_id_skipped(self):
        sa = self._raw_sa(unique_id="")
        assert self.normalizer.normalize([sa]) == []

    def test_asset_id_is_deterministic(self):
        sa = self._raw_sa(unique_id="555666777")
        asset_id, _ = self.normalizer.normalize([sa])[0]
        expected = generate_asset_id(CloudProvider.GCP, AssetType.GCP_SERVICE_ACCOUNT, "555666777")
        assert asset_id == expected


# ---------------------------------------------------------------------------
# LoadBalancerNormalizer
# ---------------------------------------------------------------------------


class TestLoadBalancerNormalizer:
    def setup_method(self):
        self.normalizer = LoadBalancerNormalizer()

    def _raw_lb(self, **kwargs):
        defaults = dict(
            url_map_id="444555666",
            name="my-lb",
            project_id="my-project",
            raw={},
        )
        defaults.update(kwargs)
        return RawLoadBalancer(**defaults)

    def test_asset_type_is_gcp_load_balancer(self):
        lb = self._raw_lb()
        _, create = self.normalizer.normalize([lb])[0]
        assert create.asset_type == AssetType.GCP_LOAD_BALANCER

    def test_state_is_always_active(self):
        lb = self._raw_lb()
        _, create = self.normalizer.normalize([lb])[0]
        assert create.state == AssetState.ACTIVE

    def test_public_ip_is_true(self):
        lb = self._raw_lb()
        _, create = self.normalizer.normalize([lb])[0]
        assert create.metadata.public_ip is True

    def test_region_is_none(self):
        lb = self._raw_lb()
        _, create = self.normalizer.normalize([lb])[0]
        assert create.region is None

    def test_native_id_is_url_map_id(self):
        lb = self._raw_lb(url_map_id="777888999")
        _, create = self.normalizer.normalize([lb])[0]
        assert create.native_id == "777888999"
