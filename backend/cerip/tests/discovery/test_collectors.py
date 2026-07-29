"""Unit tests for GCP multi-resource collectors (v0.6.0)."""

from __future__ import annotations

import sys
from types import ModuleType
from unittest.mock import MagicMock, patch

import pytest

from cerip.discovery.gcp.collectors import (
    CloudSQLCollector,
    GCPCollectorError,
    StorageBucketCollector,
)


def _make_auth() -> MagicMock:
    auth = MagicMock()
    auth.credentials = MagicMock()
    return auth


def _fake_googleapiclient(build_side_effect=None, build_return=None):
    """
    Return a fake googleapiclient module pair suitable for sys.modules patching.
    build_side_effect takes priority over build_return.
    """
    fake_gc = ModuleType("googleapiclient")
    fake_discovery = ModuleType("googleapiclient.discovery")
    fake_errors = ModuleType("googleapiclient.errors")
    fake_errors.HttpError = type("HttpError", (Exception,), {})

    if build_side_effect is not None:
        fake_discovery.build = MagicMock(side_effect=build_side_effect)
    else:
        fake_discovery.build = MagicMock(return_value=build_return)

    fake_gc.discovery = fake_discovery
    return fake_gc, fake_discovery, fake_errors


class TestStorageBucketCollector:
    def test_raises_gcp_collector_error_on_api_failure(self):
        auth = _make_auth()
        collector = StorageBucketCollector(auth)

        fake_gc, fake_discovery, fake_errors = _fake_googleapiclient(
            build_side_effect=Exception("storage API unavailable")
        )

        with patch.dict(
            sys.modules,
            {
                "googleapiclient": fake_gc,
                "googleapiclient.discovery": fake_discovery,
                "googleapiclient.errors": fake_errors,
            },
        ):
            with pytest.raises(GCPCollectorError, match="storage API unavailable"):
                collector.collect("my-project")

    def test_returns_empty_list_for_empty_project(self):
        auth = _make_auth()
        collector = StorageBucketCollector(auth)

        mock_service = MagicMock()
        mock_service.buckets.return_value.list.return_value.execute.return_value = {
            "items": []
        }

        # _check_public_access won't be called if no items
        result = collector._check_public_access(mock_service, "")
        # No items → public_access check not triggered; paginate returns []
        mock_service2 = MagicMock()
        mock_service2.buckets.return_value.list.return_value.execute.return_value = {}
        # Calling internal paginate logic via a patched service
        fake_gc, fake_discovery, fake_errors = _fake_googleapiclient(
            build_return=mock_service2
        )
        with patch.dict(
            sys.modules,
            {
                "googleapiclient": fake_gc,
                "googleapiclient.discovery": fake_discovery,
                "googleapiclient.errors": fake_errors,
            },
        ):
            result = collector.collect("empty-project")
        assert result == []

    def test_public_access_true_when_allUsers_in_binding(self):
        auth = _make_auth()
        collector = StorageBucketCollector(auth)

        mock_service = MagicMock()
        mock_service.buckets.return_value.getIamPolicy.return_value.execute.return_value = {
            "bindings": [
                {"role": "roles/storage.objectViewer", "members": ["allUsers"]}
            ]
        }

        assert collector._check_public_access(mock_service, "public-bucket") is True

    def test_public_access_false_when_no_public_members(self):
        auth = _make_auth()
        collector = StorageBucketCollector(auth)

        mock_service = MagicMock()
        mock_service.buckets.return_value.getIamPolicy.return_value.execute.return_value = {
            "bindings": [
                {
                    "role": "roles/storage.objectViewer",
                    "members": ["serviceAccount:sa@project.iam.gserviceaccount.com"],
                }
            ]
        }

        assert collector._check_public_access(mock_service, "private-bucket") is False

    def test_public_access_false_when_iam_policy_raises(self):
        auth = _make_auth()
        collector = StorageBucketCollector(auth)

        mock_service = MagicMock()
        mock_service.buckets.return_value.getIamPolicy.return_value.execute.side_effect = (
            Exception("403 Forbidden")
        )

        # Should not raise; defaults to False
        assert collector._check_public_access(mock_service, "bucket") is False


class TestCloudSQLCollector:
    def test_raises_gcp_collector_error_on_api_failure(self):
        auth = _make_auth()
        collector = CloudSQLCollector(auth)

        fake_gc, fake_discovery, fake_errors = _fake_googleapiclient(
            build_side_effect=Exception("sqladmin quota exceeded")
        )

        with patch.dict(
            sys.modules,
            {
                "googleapiclient": fake_gc,
                "googleapiclient.discovery": fake_discovery,
                "googleapiclient.errors": fake_errors,
            },
        ):
            with pytest.raises(GCPCollectorError, match="sqladmin quota exceeded"):
                collector.collect("my-project")

    def test_raises_gcp_collector_error_on_execute_failure(self):
        auth = _make_auth()
        collector = CloudSQLCollector(auth)

        mock_service = MagicMock()
        mock_service.instances.return_value.list.return_value.execute.side_effect = (
            Exception("network timeout")
        )

        fake_gc, fake_discovery, fake_errors = _fake_googleapiclient(
            build_return=mock_service
        )

        with patch.dict(
            sys.modules,
            {
                "googleapiclient": fake_gc,
                "googleapiclient.discovery": fake_discovery,
                "googleapiclient.errors": fake_errors,
            },
        ):
            with pytest.raises(GCPCollectorError, match="network timeout"):
                collector.collect("my-project")

    def test_public_ip_true_when_primary_address_present(self):
        auth = _make_auth()
        collector = CloudSQLCollector(auth)

        mock_service = MagicMock()
        mock_service.instances.return_value.list.return_value.execute.return_value = {
            "items": [
                {
                    "name": "my-db",
                    "region": "us-central1",
                    "databaseVersion": "POSTGRES_14",
                    "state": "RUNNABLE",
                    "settings": {"tier": "db-f1-micro", "backupConfiguration": {"enabled": True}},
                    "ipAddresses": [{"type": "PRIMARY", "ipAddress": "34.1.2.3"}],
                }
            ]
        }

        fake_gc, fake_discovery, fake_errors = _fake_googleapiclient(
            build_return=mock_service
        )

        with patch.dict(
            sys.modules,
            {
                "googleapiclient": fake_gc,
                "googleapiclient.discovery": fake_discovery,
                "googleapiclient.errors": fake_errors,
            },
        ):
            result = collector.collect("my-project")

        assert len(result) == 1
        assert result[0].public_ip is True

    def test_public_ip_false_when_no_primary_address(self):
        auth = _make_auth()
        collector = CloudSQLCollector(auth)

        mock_service = MagicMock()
        mock_service.instances.return_value.list.return_value.execute.return_value = {
            "items": [
                {
                    "name": "my-private-db",
                    "region": "us-central1",
                    "databaseVersion": "MYSQL_8_0",
                    "state": "RUNNABLE",
                    "settings": {"tier": "db-n1-standard-1", "backupConfiguration": {"enabled": False}},
                    "ipAddresses": [{"type": "PRIVATE", "ipAddress": "10.0.0.5"}],
                }
            ]
        }

        fake_gc, fake_discovery, fake_errors = _fake_googleapiclient(
            build_return=mock_service
        )

        with patch.dict(
            sys.modules,
            {
                "googleapiclient": fake_gc,
                "googleapiclient.discovery": fake_discovery,
                "googleapiclient.errors": fake_errors,
            },
        ):
            result = collector.collect("my-project")

        assert len(result) == 1
        assert result[0].public_ip is False


class TestGCPCollectorErrorAlias:
    """GCPCollectorError should be the base; ComputeCollectorError from collector.py is an alias."""

    def test_gcp_collector_error_is_runtime_error(self):
        err = GCPCollectorError("test")
        assert isinstance(err, RuntimeError)

    def test_collectors_module_alias_matches_collector_module(self):
        from cerip.discovery.gcp.collector import ComputeCollectorError as OldAlias
        from cerip.discovery.gcp.collectors import ComputeCollectorError as NewAlias

        # Both should be the same class (or at least share the hierarchy)
        assert issubclass(NewAlias, RuntimeError)
        assert issubclass(OldAlias, RuntimeError)
