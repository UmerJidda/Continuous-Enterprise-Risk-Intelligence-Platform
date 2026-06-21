"""Pydantic domain models for discovery runs."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

from cerip.models.enums import CloudProvider, DiscoveryStatus


class DiscoveryRun(BaseModel):
    """
    Represents a single discovery cycle for one cloud provider.

    A discovery run is the unit of work: one provider, one account/project,
    one time window.  Multiple runs compose into a complete inventory picture.
    Completed_at being None indicates the run is still in progress.
    """

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    provider: CloudProvider
    account_id: str | None = Field(
        default=None,
        description="AWS account ID, GCP project ID, or GitHub org scoped to this run.",
    )
    started_at: datetime
    completed_at: datetime | None = None
    status: DiscoveryStatus = DiscoveryStatus.RUNNING
    assets_discovered: int = Field(default=0, ge=0)
    assets_created: int = Field(default=0, ge=0)
    assets_updated: int = Field(default=0, ge=0)
    assets_deleted: int = Field(default=0, ge=0)
    error_message: str | None = None

    @model_validator(mode="after")
    def completed_at_after_started_at(self) -> DiscoveryRun:
        if self.completed_at is not None and self.completed_at < self.started_at:
            raise ValueError("completed_at must not be earlier than started_at")
        return self

    @model_validator(mode="after")
    def terminal_status_requires_completed_at(self) -> DiscoveryRun:
        terminal = {DiscoveryStatus.COMPLETED, DiscoveryStatus.FAILED, DiscoveryStatus.PARTIAL}
        if self.status in terminal and self.completed_at is None:
            raise ValueError(f"status={self.status.value} requires completed_at to be set")
        return self


class DiscoveryRunCreate(BaseModel):
    """Input model for starting a new discovery run."""

    provider: CloudProvider
    account_id: str | None = None


class DiscoveryRunComplete(BaseModel):
    """Input model for completing a discovery run."""

    status: DiscoveryStatus
    assets_discovered: int = Field(default=0, ge=0)
    assets_created: int = Field(default=0, ge=0)
    assets_updated: int = Field(default=0, ge=0)
    assets_deleted: int = Field(default=0, ge=0)
    error_message: str | None = None
