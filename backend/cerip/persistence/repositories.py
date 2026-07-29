"""
Repository implementations — all database I/O in one place.

These classes satisfy the port contracts defined in cerip.inventory.ports.
They are the only code that imports SQLAlchemy Session and ORM models.

Session ownership lives entirely here: each repository holds a reference
to a Session provided at construction time by the composition root.
InventoryService never sees a Session; it only sees the port interface.

Return types are domain objects (cerip.models.*), not ORM instances.
This keeps the port contracts free of SQLAlchemy types and makes the
repository boundary clean: ORM ↔ domain translation happens in _to_*
helper methods at the bottom of each class.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from cerip.inventory.ports import AssetHistoryEntry
from cerip.models.asset import Asset, AssetMetadata
from cerip.models.discovery import DiscoveryRun
from cerip.models.enums import AssetState, AssetType, ChangeType, CloudProvider, DiscoveryStatus
from cerip.persistence.orm import AssetHistoryORM, AssetORM, DiscoveryRunORM


def _as_utc(dt: datetime | None) -> datetime | None:
    """Attach UTC tzinfo to naive datetimes returned by SQLite."""
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt


def _require_utc(dt: datetime | None, field: str) -> datetime:
    """Like _as_utc but asserts non-None — ORM columns that are NOT NULL."""
    result = _as_utc(dt)
    if result is None:
        raise ValueError(f"Expected non-null datetime for {field!r}")
    return result


class SqlAlchemyDiscoveryRunRepository:
    def __init__(self, db: Session) -> None:
        self._db = db

    # ------------------------------------------------------------------
    # Port methods
    # ------------------------------------------------------------------

    def create(
        self, provider: str, account_id: str | None = None
    ) -> DiscoveryRun:
        run = DiscoveryRunORM(
            id=uuid.uuid4(),
            provider=provider,
            account_id=account_id,
        )
        self._db.add(run)
        self._db.flush()
        return self._to_domain(run)

    def get(self, run_id: uuid.UUID) -> DiscoveryRun | None:
        run = self._db.get(DiscoveryRunORM, run_id)
        return self._to_domain(run) if run else None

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
        run = self._db.get(DiscoveryRunORM, run_id)
        if run is None:
            return None
        run.status = status
        run.completed_at = datetime.now(timezone.utc)
        run.assets_discovered = assets_discovered
        run.assets_created = assets_created
        run.assets_updated = assets_updated
        run.assets_deleted = assets_deleted
        run.error_message = error_message
        self._db.flush()
        return self._to_domain(run)

    def list_recent(self, limit: int = 20) -> list[DiscoveryRun]:
        rows = (
            self._db.query(DiscoveryRunORM)
            .order_by(DiscoveryRunORM.started_at.desc())
            .limit(limit)
            .all()
        )
        return [self._to_domain(r) for r in rows]

    def delete(self, run_id: uuid.UUID) -> bool:
        run = self._db.get(DiscoveryRunORM, run_id)
        if run is None:
            return False
        self._db.delete(run)
        self._db.flush()
        return True

    def delete_all(self) -> int:
        count = self._db.query(DiscoveryRunORM).count()
        self._db.query(DiscoveryRunORM).delete()
        self._db.flush()
        return count

    def list_for_account(
        self, account_id: str, limit: int = 50
    ) -> list[DiscoveryRun]:
        rows = (
            self._db.query(DiscoveryRunORM)
            .filter(DiscoveryRunORM.account_id == account_id)
            .order_by(DiscoveryRunORM.started_at.desc())
            .limit(limit)
            .all()
        )
        return [self._to_domain(r) for r in rows]

    # ------------------------------------------------------------------
    # ORM ↔ domain translation
    # ------------------------------------------------------------------

    @staticmethod
    def _to_domain(orm: DiscoveryRunORM) -> DiscoveryRun:
        return DiscoveryRun(
            id=orm.id,
            provider=CloudProvider(orm.provider),
            account_id=orm.account_id,
            started_at=_require_utc(orm.started_at, "started_at"),
            completed_at=_as_utc(orm.completed_at),
            status=DiscoveryStatus(orm.status),
            assets_discovered=orm.assets_discovered,
            assets_created=orm.assets_created,
            assets_updated=orm.assets_updated,
            assets_deleted=orm.assets_deleted,
            error_message=orm.error_message,
        )


class SqlAlchemyAssetRepository:
    def __init__(self, db: Session) -> None:
        self._db = db

    # ------------------------------------------------------------------
    # Port methods
    # ------------------------------------------------------------------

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
        existing = self._db.get(AssetORM, asset_id)
        now = datetime.now(timezone.utc)

        if existing is None:
            orm = AssetORM(
                asset_id=asset_id,
                provider=provider,
                asset_type=asset_type,
                native_id=native_id,
                name=name,
                region=region,
                account_id=account_id,
                state=AssetState.ACTIVE,
                metadata_json=metadata_json,
                first_seen=now,
                last_seen=now,
            )
            self._db.add(orm)
            self._db.flush()
            return self._to_domain(orm), ChangeType.CREATED

        existing.name = name
        existing.region = region
        existing.account_id = account_id
        existing.state = AssetState.ACTIVE
        existing.metadata_json = metadata_json
        existing.last_seen = now
        self._db.flush()
        return self._to_domain(existing), ChangeType.UPDATED

    def get_by_id(self, asset_id: str) -> Asset | None:
        orm = self._db.get(AssetORM, asset_id)
        return self._to_domain(orm) if orm else None

    def get_by_native_id(self, provider: str, native_id: str) -> Asset | None:
        orm = (
            self._db.query(AssetORM)
            .filter(AssetORM.provider == provider, AssetORM.native_id == native_id)
            .first()
        )
        return self._to_domain(orm) if orm else None

    def mark_deleted(self, asset_id: str) -> Asset | None:
        orm = self._db.get(AssetORM, asset_id)
        if orm is None:
            return None
        orm.state = AssetState.DELETED
        orm.last_seen = datetime.now(timezone.utc)
        self._db.flush()
        return self._to_domain(orm)

    def list_active(
        self,
        provider: str | None = None,
        asset_type: str | None = None,
        account_id: str | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> list[Asset]:
        q = self._db.query(AssetORM).filter(AssetORM.state == AssetState.ACTIVE)
        if provider:
            q = q.filter(AssetORM.provider == provider)
        if asset_type:
            q = q.filter(AssetORM.asset_type == asset_type)
        if account_id:
            q = q.filter(AssetORM.account_id == account_id)
        rows = q.order_by(AssetORM.last_seen.desc()).limit(limit).offset(offset).all()
        return [self._to_domain(r) for r in rows]

    def search(
        self,
        query: str,
        limit: int = 20,
        offset: int = 0,
    ) -> list[Asset]:
        if not query or not query.strip():
            return []
        term = f"%{query.strip().lower()}%"
        rows = (
            self._db.query(AssetORM)
            .filter(AssetORM.state == AssetState.ACTIVE)
            .filter(
                or_(
                    func.lower(AssetORM.name).like(term),
                    func.lower(AssetORM.native_id).like(term),
                    func.lower(AssetORM.asset_id).like(term),
                    func.lower(AssetORM.account_id).like(term),
                    func.lower(AssetORM.provider).like(term),
                    func.lower(AssetORM.asset_type).like(term),
                    func.lower(AssetORM.region).like(term),
                )
            )
            .order_by(AssetORM.last_seen.desc())
            .limit(limit)
            .offset(offset)
            .all()
        )
        return [self._to_domain(r) for r in rows]

    def count_active(
        self,
        provider: str | None = None,
        asset_type: str | None = None,
        account_id: str | None = None,
    ) -> int:
        q = self._db.query(func.count(AssetORM.asset_id)).filter(
            AssetORM.state == AssetState.ACTIVE
        )
        if provider:
            q = q.filter(AssetORM.provider == provider)
        if asset_type:
            q = q.filter(AssetORM.asset_type == asset_type)
        if account_id:
            q = q.filter(AssetORM.account_id == account_id)
        return q.scalar() or 0

    def count_by_type(self) -> dict[str, int]:
        rows = (
            self._db.query(AssetORM.asset_type, func.count(AssetORM.asset_id))
            .filter(AssetORM.state == AssetState.ACTIVE)
            .group_by(AssetORM.asset_type)
            .all()
        )
        # SAEnum coerces rows back to enum members; use .value to guarantee plain strings.
        return {(k.value if hasattr(k, "value") else str(k)): c for k, c in rows}

    def count_by_provider(self) -> dict[str, int]:
        rows = (
            self._db.query(AssetORM.provider, func.count(AssetORM.asset_id))
            .filter(AssetORM.state == AssetState.ACTIVE)
            .group_by(AssetORM.provider).all()
        )
        return {(p.value if hasattr(p, "value") else str(p)): c for p, c in rows}

    def count_by_region(self) -> dict[str, int]:
        rows = (
            self._db.query(AssetORM.region, func.count(AssetORM.asset_id))
            .filter(AssetORM.state == AssetState.ACTIVE, AssetORM.region.isnot(None))
            .group_by(AssetORM.region).all()
        )
        return {(r.value if hasattr(r, "value") else str(r)): c for r, c in rows}

    def count_public_assets(self) -> int:
        from sqlalchemy import text
        try:
            result = self._db.execute(
                text("SELECT COUNT(*) FROM assets WHERE state = 'active' AND metadata_json->>'public_ip' = 'true'")
            ).scalar()
            return result or 0
        except Exception:
            return 0

    def list_distinct_regions(self) -> list[str]:
        rows = (
            self._db.query(AssetORM.region)
            .filter(AssetORM.state == AssetState.ACTIVE, AssetORM.region.isnot(None))
            .distinct().all()
        )
        return sorted(r[0] for r in rows if r[0])

    # ------------------------------------------------------------------
    # ORM ↔ domain translation
    # ------------------------------------------------------------------

    @staticmethod
    def _to_domain(orm: AssetORM) -> Asset:
        return Asset(
            asset_id=orm.asset_id,
            provider=CloudProvider(orm.provider),
            asset_type=AssetType(orm.asset_type),
            native_id=orm.native_id,
            name=orm.name,
            region=orm.region,
            account_id=orm.account_id,
            state=AssetState(orm.state),
            metadata=AssetMetadata(**orm.metadata_json)
            if isinstance(orm.metadata_json, dict)
            else AssetMetadata(),
            first_seen=_require_utc(orm.first_seen, "first_seen"),
            last_seen=_require_utc(orm.last_seen, "last_seen"),
        )


class SqlAlchemyAssetHistoryRepository:
    def __init__(self, db: Session) -> None:
        self._db = db

    # ------------------------------------------------------------------
    # Port methods
    # ------------------------------------------------------------------

    def record(
        self,
        asset_id: str,
        change_type: ChangeType,
        old_value: dict | None,
        new_value: dict | None,
    ) -> AssetHistoryEntry:
        orm = AssetHistoryORM(
            id=uuid.uuid4(),
            asset_id=asset_id,
            change_type=change_type,
            old_value=old_value,
            new_value=new_value,
        )
        self._db.add(orm)
        self._db.flush()
        return self._to_domain(orm)

    def list_for_asset(
        self, asset_id: str, limit: int = 50
    ) -> list[AssetHistoryEntry]:
        rows = (
            self._db.query(AssetHistoryORM)
            .filter(AssetHistoryORM.asset_id == asset_id)
            .order_by(AssetHistoryORM.timestamp.desc())
            .limit(limit)
            .all()
        )
        return [self._to_domain(r) for r in rows]

    # ------------------------------------------------------------------
    # ORM ↔ domain translation
    # ------------------------------------------------------------------

    @staticmethod
    def _to_domain(orm: AssetHistoryORM) -> AssetHistoryEntry:
        return AssetHistoryEntry(
            id=orm.id,
            asset_id=orm.asset_id,
            change_type=ChangeType(orm.change_type),
            old_value=orm.old_value,
            new_value=orm.new_value,
            timestamp=_require_utc(orm.timestamp, "timestamp"),
        )


# ---------------------------------------------------------------------------
# Backwards-compatibility aliases
# Existing tests reference the old class names.  These aliases let them pass
# without modification while the canonical names are the Sql* prefixed ones.
# ---------------------------------------------------------------------------
DiscoveryRunRepository = SqlAlchemyDiscoveryRunRepository
AssetRepository = SqlAlchemyAssetRepository
AssetHistoryRepository = SqlAlchemyAssetHistoryRepository
