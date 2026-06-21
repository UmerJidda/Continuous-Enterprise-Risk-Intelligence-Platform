"""
Integration tests for InventoryService via the composition root.

These tests use the SQLite in-memory database and the real SQLAlchemy
repository implementations (via build_inventory_service).

They verify that the full stack — service → repository → ORM → SQLite —
works end-to-end.  They do NOT test business logic (that lives in
unit/test_inventory_service_unit.py).

Test focus: persistence round-trips, history table writes, state
transitions in the database, not service logic.
"""

from __future__ import annotations

import pytest

from cerip.bootstrap import build_inventory_service
from cerip.models.enums import AssetState, ChangeType, DiscoveryStatus
from cerip.persistence.repositories import SqlAlchemyAssetHistoryRepository
from cerip.validation.identity import generate_asset_id


class TestDiscoveryRunPersistence:
    def test_run_is_persisted_and_retrieved(self, db_session):
        svc = build_inventory_service(db_session)
        run = svc.start_run(provider="aws", account_id="123456789012")
        assert run.id is not None
        assert run.status == DiscoveryStatus.RUNNING
        assert run.account_id == "123456789012"

    def test_complete_run_persists_status(self, db_session):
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
            run.id, status=DiscoveryStatus.FAILED, error_message="API timeout"
        )
        assert completed.status == DiscoveryStatus.FAILED
        assert completed.error_message == "API timeout"


class TestAssetPersistence:
    def test_asset_created_in_db(self, db_session):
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
        assert asset.asset_id == generate_asset_id("aws", "ec2_instance", "i-0abc123")
        assert asset.state == AssetState.ACTIVE
        assert change_type == ChangeType.CREATED

    def test_asset_updated_on_second_call(self, db_session):
        svc = build_inventory_service(db_session)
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

    def test_history_written_on_create(self, db_session):
        svc = build_inventory_service(db_session)
        asset, _ = svc.process_asset(
            provider="aws", asset_type="ec2_instance", native_id="i-hist",
            name="x", region=None, account_id=None, metadata={},
        )
        hist_repo = SqlAlchemyAssetHistoryRepository(db_session)
        entries = hist_repo.list_for_asset(asset.asset_id)
        assert len(entries) == 1
        assert entries[0].change_type == ChangeType.CREATED

    def test_history_written_on_update(self, db_session):
        svc = build_inventory_service(db_session)
        asset, _ = svc.process_asset(
            provider="aws", asset_type="ec2_instance", native_id="i-hist2",
            name="original", region=None, account_id=None, metadata={},
        )
        svc.process_asset(
            provider="aws", asset_type="ec2_instance", native_id="i-hist2",
            name="updated", region=None, account_id=None, metadata={},
        )
        hist_repo = SqlAlchemyAssetHistoryRepository(db_session)
        entries = hist_repo.list_for_asset(asset.asset_id)
        change_types = {e.change_type for e in entries}
        assert ChangeType.CREATED in change_types
        assert ChangeType.UPDATED in change_types

    def test_mark_deleted_persists(self, db_session):
        svc = build_inventory_service(db_session)
        asset, _ = svc.process_asset(
            provider="aws", asset_type="ec2_instance", native_id="i-del",
            name="x", region=None, account_id=None, metadata={},
        )
        deleted = svc.mark_asset_deleted(asset.asset_id)
        assert deleted.state == AssetState.DELETED

    def test_delete_history_persists(self, db_session):
        svc = build_inventory_service(db_session)
        asset, _ = svc.process_asset(
            provider="aws", asset_type="ec2_instance", native_id="i-delhist",
            name="x", region=None, account_id=None, metadata={},
        )
        svc.mark_asset_deleted(asset.asset_id)
        hist_repo = SqlAlchemyAssetHistoryRepository(db_session)
        entries = hist_repo.list_for_asset(asset.asset_id)
        change_types = [e.change_type for e in entries]
        assert ChangeType.DELETED in change_types

    def test_mark_nonexistent_returns_none(self, db_session):
        svc = build_inventory_service(db_session)
        assert svc.mark_asset_deleted("no-such-id") is None
