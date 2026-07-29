"""
In-memory fake repository implementations for unit testing.

These satisfy the port contracts in cerip.inventory.ports using plain
Python dicts — no SQLAlchemy, no SQLite, no database of any kind.

They are intentionally simple: no transaction semantics, no flush/commit,
no query optimisation.  Their job is to make InventoryService unit-testable
in complete isolation from persistence infrastructure.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

from cerip.inventory.ports import AssetHistoryEntry
from cerip.models.asset import Asset, AssetMetadata
from cerip.models.discovery import DiscoveryRun
from cerip.models.enums import AssetState, AssetType, ChangeType, CloudProvider, DiscoveryStatus


def _now() -> datetime:
    return datetime.now(timezone.utc)


class FakeDiscoveryRunRepository:
    def __init__(self) -> None:
        self._store: dict[uuid.UUID, DiscoveryRun] = {}

    def create(
        self, provider: str, account_id: str | None = None
    ) -> DiscoveryRun:
        run = DiscoveryRun(
            id=uuid.uuid4(),
            provider=CloudProvider(provider),
            account_id=account_id,
            started_at=_now(),
            status=DiscoveryStatus.RUNNING,
        )
        self._store[run.id] = run
        return run

    def get(self, run_id: uuid.UUID) -> DiscoveryRun | None:
        return self._store.get(run_id)

    def complete(
        self,
        run_id: uuid.UUID,
        status: DiscoveryStatus,
        *,
        assets_discovered: int = 0,
        assets_created: int = 0,
        assets_updated: int = 0,
        assets_deleted: int = 0,
        error_message: str | None = None,
    ) -> DiscoveryRun | None:
        run = self._store.get(run_id)
        if run is None:
            return None
        # Pydantic models are frozen — replace the stored instance.
        updated = run.model_copy(
            update=dict(
                status=status,
                completed_at=_now(),
                assets_discovered=assets_discovered,
                assets_created=assets_created,
                assets_updated=assets_updated,
                assets_deleted=assets_deleted,
                error_message=error_message,
            )
        )
        self._store[run_id] = updated
        return updated

    def list_recent(self, limit: int = 20) -> list[DiscoveryRun]:
        runs = sorted(
            self._store.values(), key=lambda r: r.started_at, reverse=True
        )
        return runs[:limit]

    def delete(self, run_id: uuid.UUID) -> bool:
        if run_id not in self._store:
            return False
        del self._store[run_id]
        return True

    def delete_all(self) -> int:
        count = len(self._store)
        self._store.clear()
        return count

    def list_for_account(
        self, account_id: str, limit: int = 50
    ) -> list[DiscoveryRun]:
        runs = sorted(
            [r for r in self._store.values() if r.account_id == account_id],
            key=lambda r: r.started_at,
            reverse=True,
        )
        return runs[:limit]


class FakeAssetRepository:
    def __init__(self) -> None:
        self._by_id: dict[str, Asset] = {}

    def upsert(
        self,
        asset_id: str,
        provider: str,
        asset_type: str,
        native_id: str,
        name: str | None,
        region: str | None,
        account_id: str | None,
        metadata_json: dict,
    ) -> tuple[Asset, ChangeType]:
        now = _now()
        existing = self._by_id.get(asset_id)
        if existing is None:
            asset = Asset(
                asset_id=asset_id,
                provider=CloudProvider(provider),
                asset_type=AssetType(asset_type),
                native_id=native_id,
                name=name,
                region=region,
                account_id=account_id,
                state=AssetState.ACTIVE,
                metadata=AssetMetadata(**metadata_json) if metadata_json else AssetMetadata(),
                first_seen=now,
                last_seen=now,
            )
            self._by_id[asset_id] = asset
            return asset, ChangeType.CREATED

        updated = existing.model_copy(
            update=dict(
                name=name,
                region=region,
                account_id=account_id,
                state=AssetState.ACTIVE,
                metadata=AssetMetadata(**metadata_json) if metadata_json else AssetMetadata(),
                last_seen=now,
            )
        )
        self._by_id[asset_id] = updated
        return updated, ChangeType.UPDATED

    def get_by_id(self, asset_id: str) -> Asset | None:
        return self._by_id.get(asset_id)

    def mark_deleted(self, asset_id: str) -> Asset | None:
        asset = self._by_id.get(asset_id)
        if asset is None:
            return None
        deleted = asset.model_copy(update={"state": AssetState.DELETED})
        self._by_id[asset_id] = deleted
        return deleted

    def list_active(
        self,
        provider: str | None = None,
        asset_type: str | None = None,
        account_id: str | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> list[Asset]:
        results = [a for a in self._by_id.values() if a.state == AssetState.ACTIVE]
        if provider:
            results = [a for a in results if a.provider == provider]
        if asset_type:
            results = [a for a in results if a.asset_type == asset_type]
        if account_id:
            results = [a for a in results if a.account_id == account_id]
        return results[offset : offset + limit]

    def search(
        self,
        query: str,
        limit: int = 20,
        offset: int = 0,
    ) -> list[Asset]:
        if not query or not query.strip():
            return []
        term = query.strip().lower()
        results = [
            a for a in self._by_id.values()
            if a.state == AssetState.ACTIVE and (
                term in (a.name or "").lower()
                or term in a.native_id.lower()
                or term in a.asset_id.lower()
                or term in (a.account_id or "").lower()
                or term in a.provider.value.lower()
                or term in a.asset_type.value.lower()
                or term in (a.region or "").lower()
            )
        ]
        return results[offset : offset + limit]

    def count_active(
        self,
        provider: str | None = None,
        asset_type: str | None = None,
        account_id: str | None = None,
    ) -> int:
        results = [a for a in self._by_id.values() if a.state == AssetState.ACTIVE]
        if provider:
            results = [a for a in results if a.provider == provider]
        if asset_type:
            results = [a for a in results if a.asset_type == asset_type]
        if account_id:
            results = [a for a in results if a.account_id == account_id]
        return len(results)

    def count_by_type(self) -> dict[str, int]:
        counts: dict[str, int] = {}
        for a in self._by_id.values():
            if a.state == AssetState.ACTIVE:
                key = a.asset_type.value
                counts[key] = counts.get(key, 0) + 1
        return counts

    def count_by_provider(self) -> dict[str, int]:
        counts: dict[str, int] = {}
        for a in self._by_id.values():
            if a.state == AssetState.ACTIVE:
                key = a.provider.value
                counts[key] = counts.get(key, 0) + 1
        return counts

    def count_by_region(self) -> dict[str, int]:
        counts: dict[str, int] = {}
        for a in self._by_id.values():
            if a.state == AssetState.ACTIVE and a.region:
                counts[a.region] = counts.get(a.region, 0) + 1
        return counts

    def count_public_assets(self) -> int:
        return sum(
            1 for a in self._by_id.values()
            if a.state == AssetState.ACTIVE and getattr(a.metadata, "public_ip", None) is True
        )

    def list_distinct_regions(self) -> list[str]:
        regions = {
            a.region for a in self._by_id.values()
            if a.state == AssetState.ACTIVE and a.region
        }
        return sorted(regions)


class FakeAssetHistoryRepository:
    def __init__(self) -> None:
        self._entries: list[AssetHistoryEntry] = []

    def record(
        self,
        asset_id: str,
        change_type: ChangeType,
        old_value: dict | None,
        new_value: dict | None,
    ) -> AssetHistoryEntry:
        entry = AssetHistoryEntry(
            id=uuid.uuid4(),
            asset_id=asset_id,
            change_type=change_type,
            old_value=old_value,
            new_value=new_value,
            timestamp=_now(),
        )
        self._entries.append(entry)
        return entry

    def list_for_asset(
        self, asset_id: str, limit: int = 50
    ) -> list[AssetHistoryEntry]:
        results = [e for e in self._entries if e.asset_id == asset_id]
        return results[-limit:]
