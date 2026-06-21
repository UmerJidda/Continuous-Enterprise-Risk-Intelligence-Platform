"""
InventoryService tests — uses the composition root (build_inventory_service).

These are integration-style tests: they hit SQLite via the real repository
implementations.  Business-logic unit tests (no DB) live in
tests/unit/test_inventory_service_unit.py.
End-to-end persistence tests live in
tests/integration/test_inventory_service_integration.py.

This file is kept for backwards-compatibility with the original test
collection path; it delegates to the composition root so the service
constructor signature no longer matters here.
"""

from __future__ import annotations

import pytest

from cerip.bootstrap import build_inventory_service
from cerip.models.enums import AssetState, ChangeType, DiscoveryStatus
from cerip.persistence.repositories import AssetHistoryRepository
from cerip.validation.identity import generate_asset_id


class TestInventoryService:
    # ------------------------------------------------------------------
    # Discovery run lifecycle
    # ------------------------------------------------------------------

    def test_start_run(self, db_session):
        svc = build_inventory_service(db_session)
        run = svc.start_run(provider="aws", account_id="123456789012")
        assert run.id is not None
        assert run.status == DiscoveryStatus.RUNNING
        assert run.account_id == "123456789012"

    def test_start_run_without_account_id(self, db_session):
        svc = build_inventory_service(db_session)
        run = svc.start_run(provider="gcp")
        assert run.account_id is None

    def test_complete_run(self, db_session):
        svc = build_inventory_service(db_session)
        run = svc.start_run(provider="aws")
        completed = svc.complete_run(
            run.id,
            status=DiscoveryStatus.COMPLETED,
            assets_discovered=3,
            assets_created=2,
            assets_updated=1,
        )
        assert completed.status == DiscoveryStatus.COMPLETED
        assert completed.assets_discovered == 3
        assert completed.completed_at is not None

    def test_complete_run_with_error(self, db_session):
        svc = build_inventory_service(db_session)
        run = svc.start_run(provider="aws")
        completed = svc.complete_run(
            run.id,
            status=DiscoveryStatus.FAILED,
            error_message="API timeout",
        )
        assert completed.status == DiscoveryStatus.FAILED
        assert completed.error_message == "API timeout"

    # ------------------------------------------------------------------
    # Asset processing
    # ------------------------------------------------------------------

    def test_process_asset_creates_new_asset(self, db_session):
        svc = build_inventory_service(db_session)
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

    def test_process_asset_updates_existing(self, db_session):
        svc = build_inventory_service(db_session)
        svc.process_asset(
            provider="aws", asset_type="ec2_instance", native_id="i-update",
            name="old-name", region="us-east-1", account_id=None,
            metadata={},
        )
        asset, change_type = svc.process_asset(
            provider="aws", asset_type="ec2_instance", native_id="i-update",
            name="new-name", region="us-west-2", account_id=None,
            metadata={"public_ip": False},
        )
        assert change_type == ChangeType.UPDATED
        assert asset.name == "new-name"
        assert asset.region == "us-west-2"

    def test_process_asset_deterministic_id(self, db_session):
        svc = build_inventory_service(db_session)
        asset, _ = svc.process_asset(
            provider="aws", asset_type="s3_bucket", native_id="my-bucket",
            name=None, region=None, account_id=None, metadata={},
        )
        assert asset.asset_id == generate_asset_id("aws", "s3_bucket", "my-bucket")

    def test_process_asset_records_history_on_create(self, db_session):
        svc = build_inventory_service(db_session)
        asset, _ = svc.process_asset(
            provider="aws", asset_type="ec2_instance", native_id="i-hist",
            name="x", region=None, account_id=None, metadata={},
        )
        hist_repo = AssetHistoryRepository(db_session)
        history = hist_repo.list_for_asset(asset.asset_id)
        assert len(history) == 1
        assert history[0].change_type == ChangeType.CREATED

    def test_process_asset_records_history_on_update(self, db_session):
        svc = build_inventory_service(db_session)
        asset, _ = svc.process_asset(
            provider="aws", asset_type="ec2_instance", native_id="i-hist2",
            name="original", region=None, account_id=None, metadata={},
        )
        svc.process_asset(
            provider="aws", asset_type="ec2_instance", native_id="i-hist2",
            name="updated", region=None, account_id=None, metadata={},
        )
        hist_repo = AssetHistoryRepository(db_session)
        history = hist_repo.list_for_asset(asset.asset_id)
        assert len(history) == 2
        change_types = {h.change_type for h in history}
        assert ChangeType.CREATED in change_types
        assert ChangeType.UPDATED in change_types

    # ------------------------------------------------------------------
    # Asset deletion
    # ------------------------------------------------------------------

    def test_mark_asset_deleted(self, db_session):
        svc = build_inventory_service(db_session)
        asset, _ = svc.process_asset(
            provider="aws", asset_type="ec2_instance", native_id="i-del",
            name="x", region=None, account_id=None, metadata={},
        )
        deleted = svc.mark_asset_deleted(asset.asset_id)
        assert deleted.state == AssetState.DELETED

    def test_mark_asset_deleted_records_history(self, db_session):
        svc = build_inventory_service(db_session)
        asset, _ = svc.process_asset(
            provider="aws", asset_type="ec2_instance", native_id="i-del-hist",
            name="x", region=None, account_id=None, metadata={},
        )
        svc.mark_asset_deleted(asset.asset_id)
        hist_repo = AssetHistoryRepository(db_session)
        history = hist_repo.list_for_asset(asset.asset_id)
        change_types = [h.change_type for h in history]
        assert ChangeType.DELETED in change_types

    def test_mark_nonexistent_asset_deleted_returns_none(self, db_session):
        svc = build_inventory_service(db_session)
        result = svc.mark_asset_deleted("nonexistent-id")
        assert result is None
