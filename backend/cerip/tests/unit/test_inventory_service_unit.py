"""
Unit tests for InventoryService.

No database.  No SQLAlchemy.  No SQLite.
InventoryService is constructed with in-memory fakes.

These tests verify business logic in complete isolation from persistence.
"""

from __future__ import annotations

import pytest

from cerip.inventory.service import InventoryService
from cerip.models.enums import AssetState, ChangeType, DiscoveryStatus
from cerip.tests.fakes import (
    FakeAssetHistoryRepository,
    FakeAssetRepository,
    FakeDiscoveryRunRepository,
)
from cerip.validation.identity import generate_asset_id


def make_service() -> tuple[
    InventoryService, FakeAssetRepository, FakeAssetHistoryRepository, FakeDiscoveryRunRepository
]:
    asset_repo = FakeAssetRepository()
    history_repo = FakeAssetHistoryRepository()
    run_repo = FakeDiscoveryRunRepository()
    svc = InventoryService(
        asset_repo=asset_repo,
        history_repo=history_repo,
        run_repo=run_repo,
    )
    return svc, asset_repo, history_repo, run_repo


class TestDiscoveryRunLifecycle:
    def test_start_run_returns_running_run(self):
        svc, *_ = make_service()
        run = svc.start_run(provider="aws", account_id="123456789012")
        assert run.id is not None
        assert run.status == DiscoveryStatus.RUNNING
        assert run.account_id == "123456789012"

    def test_start_run_without_account_id(self):
        svc, *_ = make_service()
        run = svc.start_run(provider="gcp")
        assert run.account_id is None

    def test_complete_run_transitions_status(self):
        svc, *_ = make_service()
        run = svc.start_run(provider="aws")
        completed = svc.complete_run(
            run.id,
            status=DiscoveryStatus.COMPLETED,
            assets_discovered=5,
            assets_created=3,
            assets_updated=2,
        )
        assert completed.status == DiscoveryStatus.COMPLETED
        assert completed.assets_discovered == 5
        assert completed.completed_at is not None

    def test_complete_run_records_error_message(self):
        svc, *_ = make_service()
        run = svc.start_run(provider="aws")
        result = svc.complete_run(
            run.id, status=DiscoveryStatus.FAILED, error_message="Timeout"
        )
        assert result.status == DiscoveryStatus.FAILED
        assert result.error_message == "Timeout"

    def test_complete_nonexistent_run_returns_none(self):
        import uuid
        svc, *_ = make_service()
        result = svc.complete_run(uuid.uuid4(), status=DiscoveryStatus.COMPLETED)
        assert result is None


class TestProcessAsset:
    def test_creates_new_asset(self):
        svc, *_ = make_service()
        asset, change_type = svc.process_asset(
            provider="aws",
            asset_type="ec2_instance",
            native_id="i-0abc123",
            name="web-server",
            region="us-east-1",
            account_id="123456789012",
            metadata={"public_ip": True},
        )
        assert asset.asset_id is not None
        assert asset.state == AssetState.ACTIVE
        assert change_type == ChangeType.CREATED

    def test_updates_existing_asset(self):
        svc, *_ = make_service()
        svc.process_asset(
            provider="aws", asset_type="ec2_instance", native_id="i-upd",
            name="old", region="us-east-1", account_id=None, metadata={},
        )
        asset, change_type = svc.process_asset(
            provider="aws", asset_type="ec2_instance", native_id="i-upd",
            name="new", region="us-west-2", account_id=None, metadata={},
        )
        assert change_type == ChangeType.UPDATED
        assert asset.name == "new"
        assert asset.region == "us-west-2"

    def test_asset_id_is_deterministic(self):
        svc, *_ = make_service()
        asset, _ = svc.process_asset(
            provider="aws", asset_type="s3_bucket", native_id="my-bucket",
            name=None, region=None, account_id=None, metadata={},
        )
        assert asset.asset_id == generate_asset_id("aws", "s3_bucket", "my-bucket")

    def test_create_records_history_entry(self):
        svc, _, history_repo, _ = make_service()
        asset, _ = svc.process_asset(
            provider="aws", asset_type="ec2_instance", native_id="i-hist",
            name="x", region=None, account_id=None, metadata={},
        )
        entries = history_repo.list_for_asset(asset.asset_id)
        assert len(entries) == 1
        assert entries[0].change_type == ChangeType.CREATED

    def test_update_records_history_entry(self):
        svc, _, history_repo, _ = make_service()
        asset, _ = svc.process_asset(
            provider="aws", asset_type="ec2_instance", native_id="i-hist2",
            name="original", region=None, account_id=None, metadata={},
        )
        svc.process_asset(
            provider="aws", asset_type="ec2_instance", native_id="i-hist2",
            name="updated", region=None, account_id=None, metadata={},
        )
        entries = history_repo.list_for_asset(asset.asset_id)
        change_types = {e.change_type for e in entries}
        assert ChangeType.CREATED in change_types
        assert ChangeType.UPDATED in change_types

    def test_history_new_value_captures_metadata(self):
        svc, _, history_repo, _ = make_service()
        asset, _ = svc.process_asset(
            provider="aws", asset_type="ec2_instance", native_id="i-meta",
            name="srv", region="eu-west-1", account_id=None,
            metadata={"public_ip": True},
        )
        entry = history_repo.list_for_asset(asset.asset_id)[0]
        assert entry.new_value["name"] == "srv"
        assert entry.new_value["region"] == "eu-west-1"


class TestMarkAssetDeleted:
    def test_marks_asset_as_deleted(self):
        svc, asset_repo, _, _ = make_service()
        asset, _ = svc.process_asset(
            provider="aws", asset_type="ec2_instance", native_id="i-del",
            name="x", region=None, account_id=None, metadata={},
        )
        deleted = svc.mark_asset_deleted(asset.asset_id)
        assert deleted.state == AssetState.DELETED

    def test_deletion_records_history(self):
        svc, _, history_repo, _ = make_service()
        asset, _ = svc.process_asset(
            provider="aws", asset_type="ec2_instance", native_id="i-dhist",
            name="x", region=None, account_id=None, metadata={},
        )
        svc.mark_asset_deleted(asset.asset_id)
        entries = history_repo.list_for_asset(asset.asset_id)
        change_types = [e.change_type for e in entries]
        assert ChangeType.DELETED in change_types

    def test_deletion_history_old_value_is_active(self):
        svc, _, history_repo, _ = make_service()
        asset, _ = svc.process_asset(
            provider="aws", asset_type="ec2_instance", native_id="i-dval",
            name="x", region=None, account_id=None, metadata={},
        )
        svc.mark_asset_deleted(asset.asset_id)
        del_entry = next(
            e for e in history_repo.list_for_asset(asset.asset_id)
            if e.change_type == ChangeType.DELETED
        )
        assert del_entry.old_value == {"state": AssetState.ACTIVE}
        assert del_entry.new_value == {"state": AssetState.DELETED}

    def test_nonexistent_asset_returns_none(self):
        svc, *_ = make_service()
        assert svc.mark_asset_deleted("no-such-id") is None

    def test_nonexistent_asset_records_no_history(self):
        svc, _, history_repo, _ = make_service()
        svc.mark_asset_deleted("no-such-id")
        assert history_repo._entries == []
