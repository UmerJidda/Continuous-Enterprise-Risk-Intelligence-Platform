"""
GCP Compute Instance Normalizer — Task 3.

Converts RawComputeInstance records (provider-native shape) into
cerip.models.asset.AssetCreate records (CERIP domain shape).

This layer is the seam between "what GCP told us" and "what CERIP stores."
Changing GCP field names means touching only this file.

Mapping:
    GCP field               → CERIP field
    -----------------------------------------------
    instance.instance_id    → native_id  (stable numeric GCP resource ID)
    instance.name           → name
    instance.zone           → region     (zone as the finest granularity)
    project_id              → account_id
    instance.status         → AssetState (see _map_status)
    all of the above +
    machine_type, labels,
    network_interfaces,
    tags, raw               → metadata

Why instance_id (numeric) as native_id, not instance name?
    GCP allows renaming instances without changing the underlying resource.
    Using the numeric ID as native_id means the SHA-256 asset_id is stable
    across renames — a renamed instance is an UPDATE, not a DELETE + CREATE.

Why zone as region?
    CERIP's region field is a string — zone is the correct granularity for
    Compute Engine (GCE instances are zonal, not regional).  Mapping to zone
    keeps the value meaningful and queryable.
"""

from __future__ import annotations

import logging
from typing import Any

from cerip.discovery.gcp.models import RawComputeInstance
from cerip.models.asset import AssetCreate, AssetMetadata
from cerip.models.enums import AssetState, AssetType, CloudProvider
from cerip.validation.identity import generate_asset_id

logger = logging.getLogger(__name__)

# GCP statuses that map to CERIP ACTIVE
_ACTIVE_STATUSES = {"RUNNING", "STAGING", "PROVISIONING", "REPAIRING"}

# GCP statuses that map to CERIP DELETED / soft-deleted
_DELETED_STATUSES = {"TERMINATED", "DEPROVISIONING", "SUSPENDING", "SUSPENDED"}


class ComputeInstanceNormalizer:
    """
    Converts a list of RawComputeInstance into (asset_id, AssetCreate) pairs.

    Returns a list of (asset_id, AssetCreate) so the caller (GCPDiscoveryService)
    can pass asset_id directly to InventoryService.process_asset without
    re-computing it.

    Why return asset_id separately?
        process_asset() re-derives asset_id internally via generate_asset_id().
        Returning it here makes the normalizer's contract explicit in tests
        without requiring a test to import generate_asset_id independently.
    """

    def normalize(
        self, instances: list[RawComputeInstance]
    ) -> list[tuple[str, AssetCreate]]:
        """
        Normalize raw instances to CERIP AssetCreate objects.

        Returns:
            List of (asset_id, AssetCreate) in input order.
        """
        results: list[tuple[str, AssetCreate]] = []
        for inst in instances:
            pair = self._normalize_one(inst)
            if pair is not None:
                results.append(pair)
        logger.debug("Normalized %d/%d instances", len(results), len(instances))
        return results

    # ------------------------------------------------------------------
    # Private
    # ------------------------------------------------------------------

    def _normalize_one(
        self, inst: RawComputeInstance
    ) -> tuple[str, AssetCreate] | None:
        """
        Convert a single RawComputeInstance.

        Returns None and logs a warning if the instance lacks a usable native_id.
        """
        native_id = inst.instance_id.strip()
        if not native_id:
            logger.warning(
                "Skipping instance with empty instance_id: name=%r project=%r",
                inst.name,
                inst.project_id,
            )
            return None

        asset_id = generate_asset_id(CloudProvider.GCP, AssetType.GCE_INSTANCE, native_id)
        state = _map_status(inst.status)
        metadata = _build_metadata(inst)

        create = AssetCreate(
            provider=CloudProvider.GCP,
            asset_type=AssetType.GCE_INSTANCE,
            native_id=native_id,
            name=inst.name or None,
            region=inst.zone or None,
            account_id=inst.project_id or None,
            state=state,
            metadata=metadata,
        )
        return asset_id, create


def _map_status(gcp_status: str) -> AssetState:
    """
    Map a GCP instance lifecycle status to a CERIP AssetState.

        RUNNING / STAGING / PROVISIONING / REPAIRING → ACTIVE
        TERMINATED / DEPROVISIONING / SUSPENDING / SUSPENDED → DELETED
        anything else → UNKNOWN
    """
    upper = gcp_status.upper()
    if upper in _ACTIVE_STATUSES:
        return AssetState.ACTIVE
    if upper in _DELETED_STATUSES:
        return AssetState.DELETED
    return AssetState.UNKNOWN


def _build_metadata(inst: RawComputeInstance) -> AssetMetadata:
    """
    Build an AssetMetadata from a RawComputeInstance.

    public_ip is True when any networkInterface has an accessConfig with
    an assigned natIP — the signal that the instance is internet-accessible.
    This is a security-relevant field used in AP-01 (public compute exposure).

    Relationship fields (network_id, subnet_id, service_account, etc.) are stored
    as top-level extra fields on AssetMetadata for Phase 2 graph projection.
    """
    has_public_ip = _has_public_ip(inst.network_interfaces)
    tags_as_dict: dict[str, str] = {t: "" for t in inst.tags}
    # Merge GCP labels into tags so they're queryable uniformly
    tags_as_dict.update(inst.labels)

    # Extract network relationship fields from first interface
    network_id: str | None = None
    subnet_id: str | None = None
    private_ip: str | None = None
    if inst.network_interfaces:
        iface = inst.network_interfaces[0]
        network_id = iface.get("network")
        subnet_id = iface.get("subnetwork")
        private_ip = iface.get("networkIP")

    # Extract service account email for IAM relationship projection
    service_account: str | None = None
    sas = inst.raw.get("serviceAccounts", [])
    if sas:
        service_account = sas[0].get("email")

    raw_payload: dict[str, Any] = {
        "machine_type": inst.machine_type,
        "zone": inst.zone,
        "gcp_status": inst.status,
        "labels": inst.labels,
        "network_tags": inst.tags,
        "network_interfaces": inst.network_interfaces,
        **inst.raw,
    }

    return AssetMetadata(
        public_ip=has_public_ip,
        public_access=has_public_ip,
        region=inst.zone,
        tags=tags_as_dict,
        raw=raw_payload,
        # Relationship fields preserved for Phase 2 graph projection
        zone=inst.zone,
        machine_type=inst.machine_type,
        network_id=network_id,
        subnet_id=subnet_id,
        private_ip=private_ip,
        service_account=service_account,
        target_tags=inst.tags,
    )


def _has_public_ip(network_interfaces: list[dict[str, Any]]) -> bool:
    """
    Return True if any network interface has an external (NAT) IP assigned.

    A GCE instance with a natIP in any accessConfig is reachable from the
    internet — the key reachability signal for AP-01 detection.
    """
    for iface in network_interfaces:
        for ac in iface.get("accessConfigs", []):
            if ac.get("natIP"):
                return True
    return False
