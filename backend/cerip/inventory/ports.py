"""
Repository port contracts for the inventory layer.

These are the only abstractions InventoryService depends on.
Nothing in this file imports SQLAlchemy, ORM models, or any
persistence-layer implementation.

Why Protocol over ABC:
  - Structural subtyping: existing classes satisfy a Protocol without
    inheriting from it.  The SQLAlchemy repository classes implement
    these contracts purely by having the right method signatures —
    no `class SqlAlchemyAssetRepository(AssetRepositoryPort)` boilerplate
    needed.  Fake implementations in tests do the same.
  - Lighter coupling: adding a Protocol to an existing class hierarchy
    requires zero changes to that hierarchy.  ABC inheritance couples the
    hierarchy to the interface definition location.
  - Composable: a class can satisfy multiple Protocols simultaneously
    without a diamond-inheritance problem.
  - Tradeoff vs ABC: ABCs provide `@abstractmethod` enforcement at
    instantiation time and show up in `__mro__`, making "does X implement
    this interface?" a simple isinstance check.  Protocols require
    `runtime_checkable` for isinstance and don't enforce at instantiation
    time.  For CERIP's use case — constructor-injected repositories whose
    types are verified by the static type checker, not runtime isinstance
    — Protocol is the right choice.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Protocol, runtime_checkable

from cerip.models.asset import Asset
from cerip.models.discovery import DiscoveryRun
from cerip.models.enums import ChangeType, DiscoveryStatus


@dataclass(frozen=True)
class AssetHistoryEntry:
    """
    Plain-data representation of a single asset history row.

    Returned by AssetHistoryRepositoryPort.list_for_asset so callers
    (tests, API handlers) never receive ORM instances.
    """

    id: uuid.UUID
    asset_id: str
    change_type: ChangeType
    old_value: dict | None
    new_value: dict | None
    timestamp: datetime


@runtime_checkable
class DiscoveryRunRepositoryPort(Protocol):
    def create(
        self, provider: str, account_id: str | None = None
    ) -> DiscoveryRun: ...

    def get(self, run_id: uuid.UUID) -> DiscoveryRun | None: ...

    def list_for_account(
        self, account_id: str, limit: int = 50
    ) -> list[DiscoveryRun]: ...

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
    ) -> DiscoveryRun | None: ...

    def list_recent(self, limit: int = 20) -> list[DiscoveryRun]: ...

    def delete(self, run_id: uuid.UUID) -> bool: ...

    def delete_all(self) -> int: ...


@runtime_checkable
class AssetRepositoryPort(Protocol):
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
    ) -> tuple[Asset, ChangeType]: ...

    def get_by_id(self, asset_id: str) -> Asset | None: ...

    def mark_deleted(self, asset_id: str) -> Asset | None: ...

    def list_active(
        self,
        provider: str | None = None,
        asset_type: str | None = None,
        account_id: str | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> list[Asset]: ...

    def search(
        self,
        query: str,
        limit: int = 20,
        offset: int = 0,
    ) -> list[Asset]: ...

    def count_active(
        self,
        provider: str | None = None,
        asset_type: str | None = None,
        account_id: str | None = None,
    ) -> int: ...

    def count_by_type(self) -> dict[str, int]: ...

    def count_by_provider(self) -> dict[str, int]: ...

    def count_by_region(self) -> dict[str, int]: ...

    def count_public_assets(self) -> int: ...

    def list_distinct_regions(self) -> list[str]: ...


@runtime_checkable
class AssetHistoryRepositoryPort(Protocol):
    def record(
        self,
        asset_id: str,
        change_type: ChangeType,
        old_value: dict | None,
        new_value: dict | None,
    ) -> AssetHistoryEntry: ...

    def list_for_asset(
        self, asset_id: str, limit: int = 50
    ) -> list[AssetHistoryEntry]: ...
