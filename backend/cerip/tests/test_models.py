"""Tests for Pydantic domain models."""

from datetime import datetime, timezone, timedelta
from uuid import uuid4

import pytest
from pydantic import ValidationError

from cerip.models.asset import Asset, AssetCreate, AssetMetadata, AssetUpdate
from cerip.models.discovery import DiscoveryRun, DiscoveryRunCreate
from cerip.models.enums import (
    AssetState,
    AssetType,
    CloudProvider,
    DiscoveryStatus,
)


_NOW = datetime(2025, 6, 21, 12, 0, 0, tzinfo=timezone.utc)
_EARLIER = _NOW - timedelta(hours=1)


# ---------------------------------------------------------------------------
# AssetMetadata
# ---------------------------------------------------------------------------


class TestAssetMetadata:
    def test_defaults(self):
        m = AssetMetadata()
        assert m.public_ip is None
        assert m.tags == {}
        assert m.raw == {}

    def test_accepts_security_fields(self):
        m = AssetMetadata(public_ip=True, public_access=False, encryption_enabled=True)
        assert m.public_ip is True
        assert m.public_access is False

    def test_tags_coerced_to_str(self):
        m = AssetMetadata(tags={"env": 1, "team": "security"})
        assert m.tags == {"env": "1", "team": "security"}

    def test_none_tags_becomes_empty_dict(self):
        m = AssetMetadata(tags=None)
        assert m.tags == {}

    def test_invalid_tags_raises(self):
        with pytest.raises(ValidationError):
            AssetMetadata(tags="not-a-dict")

    def test_extra_fields_allowed(self):
        m = AssetMetadata(some_custom_field="value")
        assert m.some_custom_field == "value"


# ---------------------------------------------------------------------------
# Asset
# ---------------------------------------------------------------------------


class TestAsset:
    def _valid(self, **overrides) -> dict:
        base = dict(
            asset_id="a" * 64,
            provider=CloudProvider.AWS,
            asset_type=AssetType.EC2_INSTANCE,
            native_id="i-0123456789abcdef0",
            first_seen=_EARLIER,
            last_seen=_NOW,
        )
        base.update(overrides)
        return base

    def test_valid_asset(self):
        a = Asset(**self._valid())
        assert a.provider == CloudProvider.AWS
        assert a.state == AssetState.ACTIVE

    def test_native_id_stripped(self):
        a = Asset(**self._valid(native_id="  i-abc  "))
        assert a.native_id == "i-abc"

    def test_last_seen_before_first_seen_raises(self):
        with pytest.raises(ValidationError, match="last_seen"):
            Asset(**self._valid(first_seen=_NOW, last_seen=_EARLIER))

    def test_equal_timestamps_allowed(self):
        a = Asset(**self._valid(first_seen=_NOW, last_seen=_NOW))
        assert a.last_seen == a.first_seen

    def test_name_optional(self):
        a = Asset(**self._valid(name=None))
        assert a.name is None


# ---------------------------------------------------------------------------
# AssetCreate
# ---------------------------------------------------------------------------


class TestAssetCreate:
    def test_minimal_valid(self):
        ac = AssetCreate(
            provider=CloudProvider.GCP,
            asset_type=AssetType.GCE_INSTANCE,
            native_id="projects/my-proj/zones/us-central1-a/instances/my-vm",
        )
        assert ac.state == AssetState.ACTIVE

    def test_empty_native_id_raises(self):
        with pytest.raises(ValidationError):
            AssetCreate(
                provider=CloudProvider.AWS,
                asset_type=AssetType.S3_BUCKET,
                native_id="",
            )


# ---------------------------------------------------------------------------
# DiscoveryRun
# ---------------------------------------------------------------------------


class TestDiscoveryRun:
    def _valid(self, **overrides) -> dict:
        base = dict(
            id=uuid4(),
            provider=CloudProvider.AWS,
            started_at=_EARLIER,
            status=DiscoveryStatus.RUNNING,
        )
        base.update(overrides)
        return base

    def test_running_run_no_completed_at(self):
        r = DiscoveryRun(**self._valid())
        assert r.completed_at is None

    def test_completed_run_requires_completed_at(self):
        with pytest.raises(ValidationError, match="completed_at"):
            DiscoveryRun(**self._valid(status=DiscoveryStatus.COMPLETED))

    def test_failed_run_requires_completed_at(self):
        with pytest.raises(ValidationError, match="completed_at"):
            DiscoveryRun(**self._valid(status=DiscoveryStatus.FAILED))

    def test_completed_at_before_started_at_raises(self):
        with pytest.raises(ValidationError, match="completed_at"):
            DiscoveryRun(
                **self._valid(
                    status=DiscoveryStatus.COMPLETED,
                    completed_at=_EARLIER - timedelta(hours=1),
                )
            )

    def test_valid_completed_run(self):
        r = DiscoveryRun(
            **self._valid(
                status=DiscoveryStatus.COMPLETED,
                completed_at=_NOW,
                assets_discovered=10,
                assets_created=8,
                assets_updated=2,
            )
        )
        assert r.assets_discovered == 10
        assert r.completed_at == _NOW

    def test_negative_asset_counts_raise(self):
        with pytest.raises(ValidationError):
            DiscoveryRun(**self._valid(assets_discovered=-1))


# ---------------------------------------------------------------------------
# DiscoveryRunCreate
# ---------------------------------------------------------------------------


class TestDiscoveryRunCreate:
    def test_provider_only(self):
        rc = DiscoveryRunCreate(provider=CloudProvider.GITHUB)
        assert rc.account_id is None
