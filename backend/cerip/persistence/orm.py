"""
SQLAlchemy 2.0 ORM models.

Three tables:
  - discovery_runs   : one row per provider scan cycle
  - assets           : current state of every discovered resource
  - asset_history    : append-only changelog of every state change

Design decisions:
  - UUIDs as primary keys on discovery_runs and asset_history, generated at the
    application layer (not the DB) so the ID is known before the INSERT.
  - asset_id on the assets table is a deterministic SHA-256 hash produced by
    cerip.validation.identity.generate_asset_id — stable identity key across
    rescans, distinct from a random UUID.
  - metadata_json stores the full raw API response as JSONB on PostgreSQL.
    UUIDType and JSONType are dialect-aware shims so the same ORM models work
    against SQLite in unit tests without changes.
  - asset_history rows are only ever inserted, never updated or deleted.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import (
    JSON,
    DateTime,
    Enum as SAEnum,
    ForeignKey,
    Index,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID as PG_UUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship
from sqlalchemy.types import TypeDecorator, String as SAString

from cerip.models.enums import AssetState, AssetType, ChangeType, CloudProvider, DiscoveryStatus


# ---------------------------------------------------------------------------
# Dialect-aware column types
# ---------------------------------------------------------------------------


class UUIDType(TypeDecorator):
    """
    Native UUID on PostgreSQL; CHAR(36) string on SQLite (for unit tests).
    Always returns uuid.UUID objects from the ORM.
    """

    impl = SAString(36)
    cache_ok = True

    def load_dialect_impl(self, dialect: Any) -> Any:
        if dialect.name == "postgresql":
            return dialect.type_descriptor(PG_UUID(as_uuid=True))
        return dialect.type_descriptor(SAString(36))

    def process_bind_param(self, value: Any, dialect: Any) -> Any:
        if value is None:
            return None
        if dialect.name == "postgresql":
            return value
        return str(value)

    def process_result_value(self, value: Any, dialect: Any) -> uuid.UUID | None:
        if value is None:
            return None
        if isinstance(value, uuid.UUID):
            return value
        return uuid.UUID(value)


class JSONType(TypeDecorator):
    """JSONB on PostgreSQL; plain JSON on SQLite (for unit tests)."""

    impl = JSON
    cache_ok = True

    def load_dialect_impl(self, dialect: Any) -> Any:
        if dialect.name == "postgresql":
            return dialect.type_descriptor(JSONB())
        return dialect.type_descriptor(JSON())


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    pass


# ---------------------------------------------------------------------------
# ORM models
# ---------------------------------------------------------------------------


class DiscoveryRunORM(Base):
    __tablename__ = "discovery_runs"

    id: Mapped[uuid.UUID] = mapped_column(
        UUIDType(), primary_key=True, default=uuid.uuid4
    )
    provider: Mapped[str] = mapped_column(
        SAEnum(CloudProvider, name="cloud_provider_enum", create_type=True, native_enum=False),
        nullable=False,
    )
    account_id: Mapped[str | None] = mapped_column(String(256), nullable=True)
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow
    )
    completed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    status: Mapped[str] = mapped_column(
        SAEnum(DiscoveryStatus, name="discovery_status_enum", create_type=True, native_enum=False),
        nullable=False,
        default=DiscoveryStatus.RUNNING,
    )
    assets_discovered: Mapped[int] = mapped_column(default=0, nullable=False)
    assets_created: Mapped[int] = mapped_column(default=0, nullable=False)
    assets_updated: Mapped[int] = mapped_column(default=0, nullable=False)
    assets_deleted: Mapped[int] = mapped_column(default=0, nullable=False)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)

    __table_args__ = (
        Index("ix_discovery_runs_provider", "provider"),
        Index("ix_discovery_runs_started_at", "started_at"),
    )


class AssetORM(Base):
    __tablename__ = "assets"

    # Deterministic SHA-256 hash — stable across rescans for same resource.
    asset_id: Mapped[str] = mapped_column(String(64), primary_key=True)

    provider: Mapped[str] = mapped_column(
        SAEnum(CloudProvider, name="cloud_provider_enum", create_type=False, native_enum=False),
        nullable=False,
    )
    asset_type: Mapped[str] = mapped_column(
        SAEnum(AssetType, name="asset_type_enum", create_type=True, native_enum=False),
        nullable=False,
    )
    native_id: Mapped[str] = mapped_column(Text, nullable=False)
    name: Mapped[str | None] = mapped_column(String(512), nullable=True)
    region: Mapped[str | None] = mapped_column(String(64), nullable=True)
    account_id: Mapped[str | None] = mapped_column(String(256), nullable=True)
    state: Mapped[str] = mapped_column(
        SAEnum(AssetState, name="asset_state_enum", create_type=True, native_enum=False),
        nullable=False,
        default=AssetState.ACTIVE,
    )
    metadata_json: Mapped[dict] = mapped_column(JSONType(), nullable=False, default=dict)
    first_seen: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow
    )
    last_seen: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow, onupdate=_utcnow
    )

    history: Mapped[list[AssetHistoryORM]] = relationship(
        "AssetHistoryORM", back_populates="asset", order_by="AssetHistoryORM.timestamp"
    )

    __table_args__ = (
        Index("ix_assets_provider_type", "provider", "asset_type"),
        Index("ix_assets_account_id", "account_id"),
        Index("ix_assets_state", "state"),
        Index("ix_assets_last_seen", "last_seen"),
        UniqueConstraint("provider", "native_id", name="uq_assets_provider_native_id"),
    )


class AssetHistoryORM(Base):
    """
    Append-only changelog for asset state transitions.

    Rows are only ever inserted — never updated or deleted by application code.
    This table is the source for the "what changed this week?" query.
    """

    __tablename__ = "asset_history"

    id: Mapped[uuid.UUID] = mapped_column(
        UUIDType(), primary_key=True, default=uuid.uuid4
    )
    asset_id: Mapped[str] = mapped_column(
        String(64),
        ForeignKey("assets.asset_id", ondelete="CASCADE"),
        nullable=False,
    )
    change_type: Mapped[str] = mapped_column(
        SAEnum(ChangeType, name="change_type_enum", create_type=True, native_enum=False),
        nullable=False,
    )
    old_value: Mapped[dict | None] = mapped_column(JSONType(), nullable=True)
    new_value: Mapped[dict | None] = mapped_column(JSONType(), nullable=True)
    timestamp: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow
    )

    asset: Mapped[AssetORM] = relationship("AssetORM", back_populates="history")

    __table_args__ = (
        Index("ix_asset_history_asset_id", "asset_id"),
        Index("ix_asset_history_timestamp", "timestamp"),
        Index("ix_asset_history_change_type", "change_type"),
    )
