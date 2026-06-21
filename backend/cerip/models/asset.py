"""Pydantic domain models for assets and asset metadata."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from cerip.models.enums import AssetState, AssetType, CloudProvider


class AssetMetadata(BaseModel):
    """
    Flexible container for provider-specific asset properties.

    Stores the raw, normalised subset of properties relevant to
    security analysis.  Full raw API responses live in PostgreSQL
    (assets.metadata_json); this model represents the validated
    projection used in application logic.
    """

    model_config = ConfigDict(extra="allow")

    # Common optional security-relevant fields — all providers
    public_ip: bool | None = None
    public_access: bool | None = None
    public_invoke: bool | None = None
    encryption_enabled: bool | None = None
    region: str | None = None
    tags: dict[str, str] = Field(default_factory=dict)

    # Raw provider payload — whatever the discovery worker extracted
    raw: dict[str, Any] = Field(default_factory=dict)

    @field_validator("tags", mode="before")
    @classmethod
    def coerce_tags(cls, v: Any) -> dict[str, str]:
        if v is None:
            return {}
        if not isinstance(v, dict):
            raise ValueError("tags must be a key-value mapping")
        return {str(k): str(val) for k, val in v.items()}


class Asset(BaseModel):
    """
    Core domain model for a discovered cloud asset.

    asset_id is a deterministic SHA-256 hash produced by
    cerip.validation.identity.generate_asset_id — it is stable
    across re-scans for the same physical resource.
    """

    model_config = ConfigDict(from_attributes=True)

    asset_id: str = Field(
        description="Deterministic SHA-256 identifier — see generate_asset_id()."
    )
    provider: CloudProvider
    asset_type: AssetType
    native_id: str = Field(
        min_length=1,
        description="Provider-native resource identifier (ARN, resource path, etc.).",
    )
    name: str | None = Field(
        default=None,
        description="Human-readable name; may be None if provider does not assign one.",
    )
    region: str | None = None
    account_id: str | None = Field(
        default=None,
        description="AWS account ID, GCP project ID, or GitHub org.",
    )
    state: AssetState = AssetState.ACTIVE
    metadata: AssetMetadata = Field(default_factory=AssetMetadata)
    first_seen: datetime
    last_seen: datetime

    @field_validator("native_id")
    @classmethod
    def strip_native_id(cls, v: str) -> str:
        return v.strip()

    @model_validator(mode="after")
    def last_seen_not_before_first_seen(self) -> Asset:
        if self.last_seen < self.first_seen:
            raise ValueError("last_seen must not be earlier than first_seen")
        return self


class AssetCreate(BaseModel):
    """Input model for creating a new asset record — no generated fields."""

    provider: CloudProvider
    asset_type: AssetType
    native_id: str = Field(min_length=1)
    name: str | None = None
    region: str | None = None
    account_id: str | None = None
    state: AssetState = AssetState.ACTIVE
    metadata: AssetMetadata = Field(default_factory=AssetMetadata)


class AssetUpdate(BaseModel):
    """Partial update model — all fields optional."""

    name: str | None = None
    region: str | None = None
    state: AssetState | None = None
    metadata: AssetMetadata | None = None
