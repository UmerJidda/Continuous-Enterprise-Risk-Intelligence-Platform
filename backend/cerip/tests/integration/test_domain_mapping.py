"""
Domain model mapping validation — Task 5.

These tests verify that the ORM ↔ domain translation layer (_to_domain
methods) produces correct, fully-typed domain objects.

They also prove that no ORM entity (AssetORM, DiscoveryRunORM) ever
crosses the repository boundary into InventoryService or higher layers.

What we're testing
------------------
ORM layer           → _to_domain() →  Domain layer
AssetORM            →               Asset
DiscoveryRunORM     →               DiscoveryRun
AssetHistoryORM     →               AssetHistoryEntry

All assertions use isinstance() against the domain types — confirming
that the returned object is the right type, not just structurally similar.
"""

from __future__ import annotations

import uuid
from datetime import timezone

from cerip.models.asset import Asset
from cerip.models.discovery import DiscoveryRun
from cerip.models.enums import AssetState, AssetType, ChangeType, CloudProvider, DiscoveryStatus
from cerip.inventory.ports import AssetHistoryEntry
from cerip.persistence.repositories import (
    SqlAlchemyAssetHistoryRepository,
    SqlAlchemyAssetRepository,
    SqlAlchemyDiscoveryRunRepository,
)
from cerip.persistence.orm import AssetORM, AssetHistoryORM, DiscoveryRunORM
from cerip.validation.identity import generate_asset_id


class TestDiscoveryRunMapping:
    def test_create_returns_domain_type(self, db_session) -> None:
        repo = SqlAlchemyDiscoveryRunRepository(db_session)
        run = repo.create(provider="aws", account_id="123")
        assert isinstance(run, DiscoveryRun), f"Expected DiscoveryRun, got {type(run)}"

    def test_no_orm_type_exposed(self, db_session) -> None:
        repo = SqlAlchemyDiscoveryRunRepository(db_session)
        run = repo.create(provider="aws")
        assert not isinstance(run, DiscoveryRunORM), "ORM entity leaked through boundary"

    def test_enum_fields_are_enum_instances(self, db_session) -> None:
        repo = SqlAlchemyDiscoveryRunRepository(db_session)
        run = repo.create(provider="aws")
        assert isinstance(run.provider, CloudProvider), (
            f"provider should be CloudProvider enum, got {type(run.provider)}"
        )
        assert isinstance(run.status, DiscoveryStatus), (
            f"status should be DiscoveryStatus enum, got {type(run.status)}"
        )

    def test_datetime_fields_are_timezone_aware(self, db_session) -> None:
        repo = SqlAlchemyDiscoveryRunRepository(db_session)
        run = repo.create(provider="aws")
        assert run.started_at.tzinfo is not None, "started_at must be timezone-aware"
        assert run.started_at.tzinfo == timezone.utc

    def test_complete_datetime_is_timezone_aware(self, db_session) -> None:
        repo = SqlAlchemyDiscoveryRunRepository(db_session)
        run = repo.create(provider="aws")
        completed = repo.complete(run.id, status=DiscoveryStatus.COMPLETED)
        assert completed is not None
        assert completed.completed_at is not None
        assert completed.completed_at.tzinfo is not None


class TestAssetMapping:
    def _insert(self, db_session, native_id: str = "i-map-001") -> Asset:
        repo = SqlAlchemyAssetRepository(db_session)
        asset_id = generate_asset_id("aws", "ec2_instance", native_id)
        asset, _ = repo.upsert(
            asset_id=asset_id,
            provider="aws",
            asset_type="ec2_instance",
            native_id=native_id,
            name="mapping-test",
            region="eu-west-1",
            account_id="999",
            metadata_json={"public_ip": True},
        )
        return asset

    def test_upsert_returns_domain_type(self, db_session) -> None:
        asset = self._insert(db_session)
        assert isinstance(asset, Asset), f"Expected Asset, got {type(asset)}"

    def test_no_orm_type_exposed(self, db_session) -> None:
        asset = self._insert(db_session)
        assert not isinstance(asset, AssetORM), "ORM entity leaked through boundary"

    def test_enum_fields_are_enum_instances(self, db_session) -> None:
        asset = self._insert(db_session)
        assert isinstance(asset.provider, CloudProvider)
        assert isinstance(asset.asset_type, AssetType)
        assert isinstance(asset.state, AssetState)

    def test_datetime_fields_are_timezone_aware(self, db_session) -> None:
        asset = self._insert(db_session)
        assert asset.first_seen.tzinfo is not None
        assert asset.last_seen.tzinfo is not None
        assert asset.first_seen.tzinfo == timezone.utc
        assert asset.last_seen.tzinfo == timezone.utc

    def test_field_values_round_trip(self, db_session) -> None:
        asset = self._insert(db_session, native_id="i-roundtrip")
        assert asset.provider == CloudProvider.AWS
        assert asset.asset_type == AssetType.EC2_INSTANCE
        assert asset.state == AssetState.ACTIVE
        assert asset.region == "eu-west-1"
        assert asset.account_id == "999"


class TestAssetHistoryMapping:
    def test_record_returns_domain_type(self, db_session) -> None:
        # Insert parent asset first (FK constraint)
        asset_repo = SqlAlchemyAssetRepository(db_session)
        aid = generate_asset_id("aws", "s3_bucket", "hist-map")
        asset_repo.upsert(
            asset_id=aid, provider="aws", asset_type="s3_bucket",
            native_id="hist-map", name=None, region=None,
            account_id=None, metadata_json={},
        )
        hist_repo = SqlAlchemyAssetHistoryRepository(db_session)
        entry = hist_repo.record(aid, ChangeType.CREATED, None, {"state": "active"})
        assert isinstance(entry, AssetHistoryEntry), f"Expected AssetHistoryEntry, got {type(entry)}"

    def test_no_orm_type_exposed(self, db_session) -> None:
        asset_repo = SqlAlchemyAssetRepository(db_session)
        aid = generate_asset_id("aws", "s3_bucket", "hist-map2")
        asset_repo.upsert(
            asset_id=aid, provider="aws", asset_type="s3_bucket",
            native_id="hist-map2", name=None, region=None,
            account_id=None, metadata_json={},
        )
        hist_repo = SqlAlchemyAssetHistoryRepository(db_session)
        entry = hist_repo.record(aid, ChangeType.CREATED, None, {})
        assert not isinstance(entry, AssetHistoryORM), "ORM entity leaked through boundary"

    def test_enum_field_is_enum_instance(self, db_session) -> None:
        asset_repo = SqlAlchemyAssetRepository(db_session)
        aid = generate_asset_id("aws", "s3_bucket", "hist-map3")
        asset_repo.upsert(
            asset_id=aid, provider="aws", asset_type="s3_bucket",
            native_id="hist-map3", name=None, region=None,
            account_id=None, metadata_json={},
        )
        hist_repo = SqlAlchemyAssetHistoryRepository(db_session)
        entry = hist_repo.record(aid, ChangeType.CREATED, None, {})
        assert isinstance(entry.change_type, ChangeType)

    def test_timestamp_is_timezone_aware(self, db_session) -> None:
        asset_repo = SqlAlchemyAssetRepository(db_session)
        aid = generate_asset_id("aws", "s3_bucket", "hist-map4")
        asset_repo.upsert(
            asset_id=aid, provider="aws", asset_type="s3_bucket",
            native_id="hist-map4", name=None, region=None,
            account_id=None, metadata_json={},
        )
        hist_repo = SqlAlchemyAssetHistoryRepository(db_session)
        entry = hist_repo.record(aid, ChangeType.CREATED, None, {})
        assert entry.timestamp.tzinfo is not None
        assert entry.timestamp.tzinfo == timezone.utc
