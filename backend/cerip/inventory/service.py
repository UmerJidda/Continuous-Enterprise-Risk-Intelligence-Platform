"""
Inventory service — orchestrates asset upsert, history recording, and run tracking.

Depends only on repository port contracts (cerip.inventory.ports).
No SQLAlchemy imports.  No ORM types.  No Session.
All persistence details are injected at construction time.
"""

from __future__ import annotations

import uuid

from cerip.inventory.ports import (
    AssetHistoryRepositoryPort,
    AssetRepositoryPort,
    DiscoveryRunRepositoryPort,
)
from cerip.models.asset import Asset
from cerip.models.discovery import DiscoveryRun
from cerip.models.enums import AssetState, ChangeType, DiscoveryStatus
from cerip.validation.identity import generate_asset_id


class InventoryService:
    """
    Core inventory business logic.

    Constructor receives three repository ports.  The concrete
    implementations (SQLAlchemy, in-memory fakes, future alternatives)
    are provided by the composition root — never constructed here.
    """

    def __init__(
        self,
        asset_repo: AssetRepositoryPort,
        history_repo: AssetHistoryRepositoryPort,
        run_repo: DiscoveryRunRepositoryPort,
    ) -> None:
        self._assets = asset_repo
        self._history = history_repo
        self._runs = run_repo

    # ------------------------------------------------------------------
    # Discovery run lifecycle
    # ------------------------------------------------------------------

    def start_run(
        self, provider: str, account_id: str | None = None
    ) -> DiscoveryRun:
        return self._runs.create(provider=provider, account_id=account_id)

    def complete_run(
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
        return self._runs.complete(
            run_id,
            status=status,
            assets_discovered=assets_discovered,
            assets_created=assets_created,
            assets_updated=assets_updated,
            assets_deleted=assets_deleted,
            error_message=error_message,
        )

    # ------------------------------------------------------------------
    # Asset processing
    # ------------------------------------------------------------------

    def process_asset(
        self,
        provider: str,
        asset_type: str,
        native_id: str,
        name: str | None,
        region: str | None,
        account_id: str | None,
        metadata: dict,
    ) -> tuple[Asset, ChangeType]:
        """
        Upsert an asset and record its history.

        Returns the domain Asset and the ChangeType (CREATED or UPDATED).
        """
        asset_id = generate_asset_id(provider, asset_type, native_id)
        asset, change_type = self._assets.upsert(
            asset_id=asset_id,
            provider=provider,
            asset_type=asset_type,
            native_id=native_id,
            name=name,
            region=region,
            account_id=account_id,
            metadata_json=metadata,
        )

        old_value: dict | None = {} if change_type == ChangeType.UPDATED else None
        new_value = {
            "name": name,
            "region": region,
            "state": AssetState.ACTIVE,
            "metadata_json": metadata,
        }

        self._history.record(
            asset_id=asset_id,
            change_type=change_type,
            old_value=old_value,
            new_value=new_value,
        )
        return asset, change_type

    def mark_asset_deleted(self, asset_id: str) -> Asset | None:
        asset = self._assets.mark_deleted(asset_id)
        if asset is not None:
            self._history.record(
                asset_id=asset_id,
                change_type=ChangeType.DELETED,
                old_value={"state": AssetState.ACTIVE},
                new_value={"state": AssetState.DELETED},
            )
        return asset

    # ------------------------------------------------------------------
    # Read-only query helpers (delegate to repo; no business logic)
    # ------------------------------------------------------------------

    def get_asset(self, asset_id: str) -> Asset | None:
        return self._assets.get_by_id(asset_id)

    def list_assets(
        self,
        provider: str | None = None,
        asset_type: str | None = None,
        account_id: str | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> list[Asset]:
        return self._assets.list_active(
            provider=provider,
            asset_type=asset_type,
            account_id=account_id,
            limit=limit,
            offset=offset,
        )

    def search_assets(
        self, query: str, limit: int = 20, offset: int = 0
    ) -> list[Asset]:
        return self._assets.search(query, limit=limit, offset=offset)

    def count_assets(
        self,
        provider: str | None = None,
        asset_type: str | None = None,
        account_id: str | None = None,
    ) -> int:
        return self._assets.count_active(
            provider=provider,
            asset_type=asset_type,
            account_id=account_id,
        )

    def count_assets_by_type(self) -> dict[str, int]:
        return self._assets.count_by_type()

    def get_asset_history(
        self, asset_id: str, limit: int = 50
    ) -> list:
        return self._history.list_for_asset(asset_id, limit=limit)

    def get_run(self, run_id: uuid.UUID) -> DiscoveryRun | None:
        return self._runs.get(run_id)

    def list_runs(self, limit: int = 50) -> list[DiscoveryRun]:
        return self._runs.list_recent(limit=limit)

    def delete_run(self, run_id: uuid.UUID) -> bool:
        return self._runs.delete(run_id)

    def delete_all_runs(self) -> int:
        return self._runs.delete_all()

    def count_assets_by_provider(self) -> dict[str, int]:
        return self._assets.count_by_provider()

    def count_assets_by_region(self) -> dict[str, int]:
        return self._assets.count_by_region()

    def count_public_assets(self) -> int:
        return self._assets.count_public_assets()

    def list_distinct_regions(self) -> list[str]:
        return self._assets.list_distinct_regions()
