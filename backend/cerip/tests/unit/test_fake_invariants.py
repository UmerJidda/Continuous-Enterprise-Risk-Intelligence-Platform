"""
Fake repository invariant tests — Task 4.

Validates that FakeAssetRepository, FakeDiscoveryRunRepository, and
FakeAssetHistoryRepository honor exactly the same behavioral contracts
as their SQLAlchemy counterparts.

The critical invariant: upsert() with the same asset_id MUST update
the existing record — not create a duplicate.  This is an identity
invariant, not a uniqueness constraint.  The fake must enforce it
in pure Python just as the real repo does via DB primary-key semantics.

Why this matters: if the fake silently creates duplicates, unit tests
pass while integration tests fail.  The fake would stop being a valid
substitute and test isolation would provide false confidence.
"""

from __future__ import annotations

import uuid

from cerip.models.enums import AssetState, AssetType, ChangeType, CloudProvider, DiscoveryStatus
from cerip.tests.fakes import (
    FakeAssetHistoryRepository,
    FakeAssetRepository,
    FakeDiscoveryRunRepository,
)
from cerip.validation.identity import generate_asset_id


# ---------------------------------------------------------------------------
# FakeAssetRepository
# ---------------------------------------------------------------------------

class TestFakeAssetRepositoryInvariants:
    def test_upsert_same_id_updates_not_duplicates(self) -> None:
        """
        Inserting twice with the same asset_id must update the existing
        record.  Count must remain 1.
        """
        repo = FakeAssetRepository()
        aid = generate_asset_id("aws", "ec2_instance", "i-inv-dup")

        repo.upsert(asset_id=aid, provider="aws", asset_type="ec2_instance",
                    native_id="i-inv-dup", name="first", region=None,
                    account_id=None, metadata_json={})
        repo.upsert(asset_id=aid, provider="aws", asset_type="ec2_instance",
                    native_id="i-inv-dup", name="second", region=None,
                    account_id=None, metadata_json={})

        assert len(repo._by_id) == 1, (
            f"Expected 1 asset, found {len(repo._by_id)}. "
            "FakeAssetRepository must update on repeated upsert, not duplicate."
        )
        assert repo._by_id[aid].name == "second"

    def test_first_upsert_returns_created(self) -> None:
        repo = FakeAssetRepository()
        aid = generate_asset_id("aws", "ec2_instance", "i-ct1")
        _, change_type = repo.upsert(asset_id=aid, provider="aws",
                                     asset_type="ec2_instance", native_id="i-ct1",
                                     name=None, region=None, account_id=None,
                                     metadata_json={})
        assert change_type == ChangeType.CREATED

    def test_second_upsert_returns_updated(self) -> None:
        repo = FakeAssetRepository()
        aid = generate_asset_id("aws", "ec2_instance", "i-ct2")
        repo.upsert(asset_id=aid, provider="aws", asset_type="ec2_instance",
                    native_id="i-ct2", name="v1", region=None,
                    account_id=None, metadata_json={})
        _, change_type = repo.upsert(asset_id=aid, provider="aws",
                                     asset_type="ec2_instance", native_id="i-ct2",
                                     name="v2", region=None, account_id=None,
                                     metadata_json={})
        assert change_type == ChangeType.UPDATED

    def test_mark_deleted_sets_state(self) -> None:
        repo = FakeAssetRepository()
        aid = generate_asset_id("aws", "ec2_instance", "i-del-fake")
        repo.upsert(asset_id=aid, provider="aws", asset_type="ec2_instance",
                    native_id="i-del-fake", name="x", region=None,
                    account_id=None, metadata_json={})
        deleted = repo.mark_deleted(aid)
        assert deleted is not None
        assert deleted.state == AssetState.DELETED

    def test_mark_deleted_nonexistent_returns_none(self) -> None:
        repo = FakeAssetRepository()
        assert repo.mark_deleted("no-such-id") is None

    def test_list_active_excludes_deleted(self) -> None:
        repo = FakeAssetRepository()
        aid = generate_asset_id("aws", "ec2_instance", "i-list-del")
        repo.upsert(asset_id=aid, provider="aws", asset_type="ec2_instance",
                    native_id="i-list-del", name="x", region=None,
                    account_id=None, metadata_json={})
        repo.mark_deleted(aid)
        active = repo.list_active()
        assert all(a.state == AssetState.ACTIVE for a in active)

    def test_enum_fields_are_enum_instances(self) -> None:
        """Provider and asset_type must be enum values, not raw strings."""
        repo = FakeAssetRepository()
        aid = generate_asset_id("aws", "ec2_instance", "i-enum")
        asset, _ = repo.upsert(asset_id=aid, provider="aws",
                                asset_type="ec2_instance", native_id="i-enum",
                                name=None, region=None, account_id=None,
                                metadata_json={})
        assert isinstance(asset.provider, CloudProvider), (
            f"provider should be CloudProvider, got {type(asset.provider)}"
        )
        assert isinstance(asset.asset_type, AssetType), (
            f"asset_type should be AssetType, got {type(asset.asset_type)}"
        )


# ---------------------------------------------------------------------------
# FakeDiscoveryRunRepository
# ---------------------------------------------------------------------------

class TestFakeDiscoveryRunRepositoryInvariants:
    def test_create_returns_running_status(self) -> None:
        repo = FakeDiscoveryRunRepository()
        run = repo.create(provider="aws")
        assert run.status == DiscoveryStatus.RUNNING

    def test_get_returns_same_run(self) -> None:
        repo = FakeDiscoveryRunRepository()
        run = repo.create(provider="aws")
        fetched = repo.get(run.id)
        assert fetched is not None
        assert fetched.id == run.id

    def test_get_nonexistent_returns_none(self) -> None:
        repo = FakeDiscoveryRunRepository()
        assert repo.get(uuid.uuid4()) is None

    def test_complete_transitions_status(self) -> None:
        repo = FakeDiscoveryRunRepository()
        run = repo.create(provider="aws")
        completed = repo.complete(run.id, status=DiscoveryStatus.COMPLETED,
                                  assets_discovered=5)
        assert completed is not None
        assert completed.status == DiscoveryStatus.COMPLETED
        assert completed.assets_discovered == 5
        assert completed.completed_at is not None

    def test_complete_nonexistent_returns_none(self) -> None:
        repo = FakeDiscoveryRunRepository()
        assert repo.complete(uuid.uuid4(), status=DiscoveryStatus.FAILED) is None

    def test_provider_is_enum_instance(self) -> None:
        repo = FakeDiscoveryRunRepository()
        run = repo.create(provider="aws")
        assert isinstance(run.provider, CloudProvider), (
            f"provider should be CloudProvider, got {type(run.provider)}"
        )


# ---------------------------------------------------------------------------
# FakeAssetHistoryRepository
# ---------------------------------------------------------------------------

class TestFakeAssetHistoryRepositoryInvariants:
    def test_record_appends_entry(self) -> None:
        repo = FakeAssetHistoryRepository()
        repo.record("a1", ChangeType.CREATED, None, {"state": "active"})
        assert len(repo._entries) == 1

    def test_record_returns_entry(self) -> None:
        from cerip.inventory.ports import AssetHistoryEntry
        repo = FakeAssetHistoryRepository()
        entry = repo.record("a1", ChangeType.CREATED, None, {})
        assert isinstance(entry, AssetHistoryEntry)

    def test_list_for_asset_filters_by_id(self) -> None:
        repo = FakeAssetHistoryRepository()
        repo.record("a1", ChangeType.CREATED, None, {})
        repo.record("a2", ChangeType.CREATED, None, {})
        assert len(repo.list_for_asset("a1")) == 1
        assert len(repo.list_for_asset("a2")) == 1

    def test_list_for_asset_respects_limit(self) -> None:
        repo = FakeAssetHistoryRepository()
        for _ in range(10):
            repo.record("a1", ChangeType.UPDATED, {}, {})
        assert len(repo.list_for_asset("a1", limit=3)) == 3

    def test_change_type_is_enum_instance(self) -> None:
        repo = FakeAssetHistoryRepository()
        entry = repo.record("a1", ChangeType.CREATED, None, {})
        assert isinstance(entry.change_type, ChangeType)
