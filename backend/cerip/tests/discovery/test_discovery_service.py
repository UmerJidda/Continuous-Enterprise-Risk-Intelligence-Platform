"""
Integration tests for GCPDiscoveryService — Task 7 (integration).

These tests use:
  - Real GCPDiscoveryService (no mocking)
  - Real ComputeInstanceNormalizer
  - Fake collector (returns known RawComputeInstance objects)
  - Real InventoryService backed by in-memory FakeRepositories

They prove the full pipeline: collect → normalize → persist → complete_run.
No actual GCP API calls are made.
"""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from cerip.discovery.gcp.collector import ComputeInstanceCollector
from cerip.discovery.gcp.models import RawComputeInstance
from cerip.discovery.gcp.normalizer import ComputeInstanceNormalizer
from cerip.discovery.gcp.service import GCPDiscoveryService
from cerip.inventory.service import InventoryService
from cerip.models.enums import DiscoveryStatus
from cerip.tests.fakes import (
    FakeAssetHistoryRepository,
    FakeAssetRepository,
    FakeDiscoveryRunRepository,
)


def _build_service(fake_collect_result: list[RawComputeInstance]) -> GCPDiscoveryService:
    """Wire GCPDiscoveryService with fakes and a controlled collector."""
    inventory_svc = InventoryService(
        asset_repo=FakeAssetRepository(),
        history_repo=FakeAssetHistoryRepository(),
        run_repo=FakeDiscoveryRunRepository(),
    )
    mock_auth = MagicMock()
    mock_auth.credentials = MagicMock()
    collector = ComputeInstanceCollector(mock_auth)
    collector.collect = MagicMock(return_value=fake_collect_result)  # type: ignore[method-assign]

    normalizer = ComputeInstanceNormalizer()
    return GCPDiscoveryService(inventory_svc, collector, normalizer)


def _raw(
    instance_id: str = "1234567890",
    name: str = "vm-1",
    zone: str = "us-central1-a",
    project_id: str = "my-project",
    status: str = "RUNNING",
) -> RawComputeInstance:
    return RawComputeInstance(
        instance_id=instance_id,
        name=name,
        zone=zone,
        project_id=project_id,
        status=status,
        raw={},
    )


class TestGCPDiscoveryServiceRun:
    def test_empty_project_completes_with_zero_counts(self):
        svc = _build_service([])
        result = svc.run("empty-project")
        assert result.run.status == DiscoveryStatus.COMPLETED
        assert result.assets_discovered == 0
        assert result.assets_created == 0
        assert result.assets_updated == 0
        assert result.errors == []

    def test_single_instance_creates_asset(self):
        svc = _build_service([_raw()])
        result = svc.run("my-project")
        assert result.run.status == DiscoveryStatus.COMPLETED
        assert result.assets_discovered == 1
        assert result.assets_created == 1
        assert result.assets_updated == 0

    def test_multiple_instances_all_persisted(self):
        instances = [_raw(instance_id=str(i), name=f"vm-{i}") for i in range(3)]
        svc = _build_service(instances)
        result = svc.run("my-project")
        assert result.assets_created == 3

    def test_second_run_updates_existing_assets(self):
        instances = [_raw()]
        inventory_svc = InventoryService(
            asset_repo=FakeAssetRepository(),
            history_repo=FakeAssetHistoryRepository(),
            run_repo=FakeDiscoveryRunRepository(),
        )
        mock_auth = MagicMock()
        collector = ComputeInstanceCollector(mock_auth)
        collector.collect = MagicMock(return_value=instances)  # type: ignore[method-assign]
        normalizer = ComputeInstanceNormalizer()
        svc = GCPDiscoveryService(inventory_svc, collector, normalizer)

        result1 = svc.run("my-project")
        assert result1.assets_created == 1

        result2 = svc.run("my-project")
        assert result2.assets_updated == 1
        assert result2.assets_created == 0

    def test_collector_failure_marks_run_as_failed(self):
        mock_auth = MagicMock()
        collector = ComputeInstanceCollector(mock_auth)
        from cerip.discovery.gcp.collector import ComputeCollectorError
        collector.collect = MagicMock(  # type: ignore[method-assign]
            side_effect=ComputeCollectorError("API timeout")
        )

        inventory_svc = InventoryService(
            asset_repo=FakeAssetRepository(),
            history_repo=FakeAssetHistoryRepository(),
            run_repo=FakeDiscoveryRunRepository(),
        )
        svc = GCPDiscoveryService(inventory_svc, collector, ComputeInstanceNormalizer())

        result = svc.run("broken-project")
        assert result.run.status == DiscoveryStatus.FAILED
        assert not result.success
        assert len(result.errors) == 1
        assert "API timeout" in result.errors[0]

    def test_discovery_run_account_id_is_project_id(self):
        svc = _build_service([])
        result = svc.run("target-project")
        assert result.run.account_id == "target-project"

    def test_result_success_true_on_completed(self):
        svc = _build_service([_raw()])
        result = svc.run("my-project")
        assert result.success is True

    def test_result_success_false_on_failed(self):
        mock_auth = MagicMock()
        collector = ComputeInstanceCollector(mock_auth)
        from cerip.discovery.gcp.collector import ComputeCollectorError
        collector.collect = MagicMock(side_effect=ComputeCollectorError("err"))  # type: ignore[method-assign]

        inventory_svc = InventoryService(
            asset_repo=FakeAssetRepository(),
            history_repo=FakeAssetHistoryRepository(),
            run_repo=FakeDiscoveryRunRepository(),
        )
        svc = GCPDiscoveryService(inventory_svc, collector, ComputeInstanceNormalizer())
        result = svc.run("p")
        assert result.success is False

    def test_partial_status_on_per_asset_errors(self):
        """If normalize returns bad data causing process_asset to fail, status is PARTIAL."""
        inventory_svc = InventoryService(
            asset_repo=FakeAssetRepository(),
            history_repo=FakeAssetHistoryRepository(),
            run_repo=FakeDiscoveryRunRepository(),
        )
        mock_auth = MagicMock()
        collector = ComputeInstanceCollector(mock_auth)
        collector.collect = MagicMock(return_value=[_raw()])  # type: ignore[method-assign]

        # Patch process_asset to raise for the first call
        call_count = [0]
        original_process = inventory_svc.process_asset

        def failing_process(*args, **kwargs):
            call_count[0] += 1
            if call_count[0] == 1:
                raise RuntimeError("simulated persist failure")
            return original_process(*args, **kwargs)

        inventory_svc.process_asset = failing_process  # type: ignore[method-assign]

        svc = GCPDiscoveryService(inventory_svc, collector, ComputeInstanceNormalizer())
        result = svc.run("p")
        assert result.run.status == DiscoveryStatus.PARTIAL
        assert len(result.errors) == 1
