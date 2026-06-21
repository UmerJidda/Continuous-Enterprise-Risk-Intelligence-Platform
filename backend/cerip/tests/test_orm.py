"""Tests for ORM models and repository layer."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

import pytest

from cerip.models.asset import Asset
from cerip.models.enums import AssetState, AssetType, ChangeType, CloudProvider, DiscoveryStatus
from cerip.persistence.orm import AssetHistoryORM, AssetORM, DiscoveryRunORM
from cerip.persistence.repositories import (
    AssetHistoryRepository,
    AssetRepository,
    DiscoveryRunRepository,
)
from cerip.validation.identity import generate_asset_id


_NOW = datetime(2025, 6, 21, 12, 0, 0, tzinfo=timezone.utc)


# ---------------------------------------------------------------------------
# DiscoveryRunRepository
# ---------------------------------------------------------------------------


class TestDiscoveryRunRepository:
    def test_create_run(self, db_session):
        repo = DiscoveryRunRepository(db_session)
        run = repo.create(provider="aws", account_id="123456789012")
        assert run.id is not None
        assert run.provider == "aws"
        assert run.account_id == "123456789012"
        assert run.status == DiscoveryStatus.RUNNING

    def test_create_run_no_account_id(self, db_session):
        repo = DiscoveryRunRepository(db_session)
        run = repo.create(provider="gcp")
        assert run.account_id is None

    def test_get_run(self, db_session):
        repo = DiscoveryRunRepository(db_session)
        run = repo.create(provider="aws")
        fetched = repo.get(run.id)
        assert fetched is not None
        assert fetched.id == run.id

    def test_get_nonexistent_returns_none(self, db_session):
        repo = DiscoveryRunRepository(db_session)
        assert repo.get(uuid.uuid4()) is None

    def test_complete_run(self, db_session):
        repo = DiscoveryRunRepository(db_session)
        run = repo.create(provider="aws")
        completed = repo.complete(
            run.id,
            status=DiscoveryStatus.COMPLETED,
            assets_discovered=5,
            assets_created=3,
            assets_updated=2,
        )
        assert completed.status == DiscoveryStatus.COMPLETED
        assert completed.assets_discovered == 5
        assert completed.completed_at is not None

    def test_complete_nonexistent_returns_none(self, db_session):
        repo = DiscoveryRunRepository(db_session)
        result = repo.complete(uuid.uuid4(), status=DiscoveryStatus.FAILED)
        assert result is None

    def test_list_recent(self, db_session):
        repo = DiscoveryRunRepository(db_session)
        for _ in range(3):
            repo.create(provider="aws")
        runs = repo.list_recent(limit=10)
        assert len(runs) == 3


# ---------------------------------------------------------------------------
# AssetRepository
# ---------------------------------------------------------------------------


class TestAssetRepository:
    def _make_asset(self, db_session, native_id: str = "i-001") -> Asset:
        repo = AssetRepository(db_session)
        asset_id = generate_asset_id("aws", "ec2_instance", native_id)
        asset, _ = repo.upsert(
            asset_id=asset_id,
            provider="aws",
            asset_type="ec2_instance",
            native_id=native_id,
            name="test-instance",
            region="us-east-1",
            account_id="123456789012",
            metadata_json={"public_ip": True},
        )
        return asset

    def test_create_asset(self, db_session):
        asset = self._make_asset(db_session)
        assert asset.asset_id is not None
        assert asset.state == AssetState.ACTIVE

    def test_upsert_returns_created_on_first_call(self, db_session):
        repo = AssetRepository(db_session)
        asset_id = generate_asset_id("aws", "ec2_instance", "i-new")
        _, change_type = repo.upsert(
            asset_id=asset_id,
            provider="aws",
            asset_type="ec2_instance",
            native_id="i-new",
            name="x",
            region=None,
            account_id=None,
            metadata_json={},
        )
        assert change_type == ChangeType.CREATED

    def test_upsert_returns_updated_on_second_call(self, db_session):
        repo = AssetRepository(db_session)
        asset_id = generate_asset_id("aws", "ec2_instance", "i-existing")
        repo.upsert(
            asset_id=asset_id, provider="aws", asset_type="ec2_instance",
            native_id="i-existing", name="original", region=None,
            account_id=None, metadata_json={},
        )
        _, change_type = repo.upsert(
            asset_id=asset_id, provider="aws", asset_type="ec2_instance",
            native_id="i-existing", name="updated", region=None,
            account_id=None, metadata_json={},
        )
        assert change_type == ChangeType.UPDATED

    def test_upsert_updates_name(self, db_session):
        repo = AssetRepository(db_session)
        asset_id = generate_asset_id("aws", "ec2_instance", "i-update")
        repo.upsert(
            asset_id=asset_id, provider="aws", asset_type="ec2_instance",
            native_id="i-update", name="old-name", region=None,
            account_id=None, metadata_json={},
        )
        asset, _ = repo.upsert(
            asset_id=asset_id, provider="aws", asset_type="ec2_instance",
            native_id="i-update", name="new-name", region=None,
            account_id=None, metadata_json={},
        )
        assert asset.name == "new-name"

    def test_get_by_id(self, db_session):
        asset = self._make_asset(db_session)
        repo = AssetRepository(db_session)
        fetched = repo.get_by_id(asset.asset_id)
        assert fetched is not None
        assert fetched.asset_id == asset.asset_id

    def test_get_by_native_id(self, db_session):
        self._make_asset(db_session, native_id="i-native")
        repo = AssetRepository(db_session)
        fetched = repo.get_by_native_id("aws", "i-native")
        assert fetched is not None
        assert fetched.native_id == "i-native"

    def test_mark_deleted(self, db_session):
        asset = self._make_asset(db_session)
        repo = AssetRepository(db_session)
        deleted = repo.mark_deleted(asset.asset_id)
        assert deleted.state == AssetState.DELETED

    def test_mark_deleted_nonexistent_returns_none(self, db_session):
        repo = AssetRepository(db_session)
        assert repo.mark_deleted("nonexistent-id") is None

    def test_list_active_excludes_deleted(self, db_session):
        asset = self._make_asset(db_session)
        repo = AssetRepository(db_session)
        repo.mark_deleted(asset.asset_id)
        active = repo.list_active()
        assert all(a.state == AssetState.ACTIVE for a in active)


# ---------------------------------------------------------------------------
# AssetHistoryRepository
# ---------------------------------------------------------------------------


class TestAssetHistoryRepository:
    def test_record_history(self, db_session):
        asset_repo = AssetRepository(db_session)
        asset_id = generate_asset_id("aws", "s3_bucket", "my-bucket")
        asset_repo.upsert(
            asset_id=asset_id, provider="aws", asset_type="s3_bucket",
            native_id="my-bucket", name="my-bucket", region=None,
            account_id=None, metadata_json={},
        )
        hist_repo = AssetHistoryRepository(db_session)
        entry = hist_repo.record(
            asset_id=asset_id,
            change_type=ChangeType.CREATED,
            old_value=None,
            new_value={"state": "active"},
        )
        assert entry.id is not None
        assert entry.change_type == ChangeType.CREATED

    def test_list_for_asset(self, db_session):
        asset_repo = AssetRepository(db_session)
        asset_id = generate_asset_id("aws", "s3_bucket", "list-bucket")
        asset_repo.upsert(
            asset_id=asset_id, provider="aws", asset_type="s3_bucket",
            native_id="list-bucket", name=None, region=None,
            account_id=None, metadata_json={},
        )
        hist_repo = AssetHistoryRepository(db_session)
        hist_repo.record(asset_id, ChangeType.CREATED, None, {"state": "active"})
        hist_repo.record(asset_id, ChangeType.UPDATED, {"state": "active"}, {"state": "active"})

        entries = hist_repo.list_for_asset(asset_id)
        assert len(entries) == 2
