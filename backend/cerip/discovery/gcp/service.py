"""
GCP Discovery Service — Task 4.

Orchestration layer that executes the full discovery pipeline for a GCP project:

    1. Start a DiscoveryRun (via InventoryService)
    2. Collect raw Compute Engine instances (ComputeInstanceCollector)
    3. Normalize to CERIP AssetCreate objects (ComputeInstanceNormalizer)
    4. Persist each asset + history via InventoryService.process_asset()
    5. Complete the DiscoveryRun with final counters

Why does the service own the try/except around collect()?
    If the GCP API call fails entirely (auth error, quota exceeded, network
    timeout) we want to mark the run as FAILED with an error message, not
    leave it stuck in RUNNING.  Any partial success uses DiscoveryStatus.PARTIAL.

Why does persist happen in a loop rather than a batch?
    InventoryService.process_asset() is already idempotent (upsert).  Calling
    it once per asset keeps the service layer simple and matches how the
    inventory port contract is defined — there is no batch_upsert() on the port.
    A batch optimization can be added to the repository later without changing
    this service.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass, field

from cerip.discovery.gcp.auth import GCPAuthenticator
from cerip.discovery.gcp.collector import ComputeCollectorError, ComputeInstanceCollector
from cerip.discovery.gcp.normalizer import ComputeInstanceNormalizer
from cerip.inventory.service import InventoryService
from cerip.models.discovery import DiscoveryRun
from cerip.models.enums import ChangeType, DiscoveryStatus

# Stage names emitted via the on_stage callback.
STAGE_DISCOVERING = "Discovering Compute"
STAGE_NORMALIZING = "Normalizing Assets"
STAGE_PERSISTING  = "Persisting Assets"
STAGE_RECORDING   = "Recording History"
STAGE_COMPLETING  = "Completing Discovery"

logger = logging.getLogger(__name__)


@dataclass
class DiscoveryResult:
    """Summary returned by GCPDiscoveryService.run()."""

    run: DiscoveryRun
    assets_discovered: int = 0
    assets_created: int = 0
    assets_updated: int = 0
    errors: list[str] = field(default_factory=list)

    @property
    def success(self) -> bool:
        return self.run.status in {DiscoveryStatus.COMPLETED, DiscoveryStatus.PARTIAL}


class GCPDiscoveryService:
    """
    Orchestrates GCP Compute Engine discovery for a single project.

    All dependencies are constructor-injected — the service has no knowledge
    of how credentials are obtained, how the API is called, or how persistence
    is implemented.  This makes it fully unit-testable with fakes.
    """

    def __init__(
        self,
        inventory_service: InventoryService,
        collector: ComputeInstanceCollector,
        normalizer: ComputeInstanceNormalizer,
    ) -> None:
        self._inventory = inventory_service
        self._collector = collector
        self._normalizer = normalizer

    def run(
        self,
        project_id: str,
        on_stage: Callable[[str, int], None] | None = None,
    ) -> DiscoveryResult:
        """
        Execute a full discovery cycle for the given GCP project.

        Args:
            project_id: GCP project to scan.
            on_stage: optional callback(stage_name, assets_so_far) invoked at
                      each pipeline stage so callers can surface live progress.
                      Called on the same thread as run(), so it should be fast.

        Returns a DiscoveryResult regardless of success or failure.
        The caller can inspect result.run.status and result.errors for details.
        """
        def _emit(stage: str, n: int = 0) -> None:
            if on_stage:
                on_stage(stage, n)

        logger.info("Starting GCP discovery for project %r", project_id)
        run = self._inventory.start_run(provider="gcp", account_id=project_id)
        result = DiscoveryResult(run=run)

        _emit(STAGE_DISCOVERING)
        try:
            raw_instances = self._collector.collect(project_id)
        except ComputeCollectorError as exc:
            logger.error("Collection failed for project %r: %s", project_id, exc)
            result.errors.append(str(exc))
            completed = self._inventory.complete_run(
                run.id,
                status=DiscoveryStatus.FAILED,
                error_message=str(exc),
            )
            if completed:
                result.run = completed
            return result

        result.assets_discovered = len(raw_instances)
        logger.info(
            "Collected %d raw instance(s) from project %r",
            result.assets_discovered,
            project_id,
        )
        _emit(STAGE_NORMALIZING, result.assets_discovered)

        normalized = self._normalizer.normalize(raw_instances)
        asset_errors: list[str] = []

        _emit(STAGE_PERSISTING, result.assets_discovered)
        for _asset_id, asset_create in normalized:
            try:
                _asset, change_type = self._inventory.process_asset(
                    provider=asset_create.provider.value,
                    asset_type=asset_create.asset_type.value,
                    native_id=asset_create.native_id,
                    name=asset_create.name,
                    region=asset_create.region,
                    account_id=asset_create.account_id,
                    metadata=asset_create.metadata.model_dump(),
                )
                if change_type == ChangeType.CREATED:
                    result.assets_created += 1
                else:
                    result.assets_updated += 1
            except Exception as exc:  # noqa: BLE001
                msg = f"Failed to persist asset native_id={_asset_id!r}: {exc}"
                logger.warning(msg)
                asset_errors.append(msg)

        result.errors.extend(asset_errors)
        _emit(STAGE_RECORDING, result.assets_discovered)

        final_status = (
            DiscoveryStatus.FAILED
            if result.assets_discovered == 0 and asset_errors
            else DiscoveryStatus.PARTIAL
            if asset_errors
            else DiscoveryStatus.COMPLETED
        )
        error_summary = "; ".join(asset_errors) if asset_errors else None

        _emit(STAGE_COMPLETING, result.assets_discovered)
        completed_run = self._inventory.complete_run(
            run.id,
            status=final_status,
            assets_discovered=result.assets_discovered,
            assets_created=result.assets_created,
            assets_updated=result.assets_updated,
            error_message=error_summary,
        )
        if completed_run:
            result.run = completed_run

        logger.info(
            "Discovery complete for project %r: status=%s discovered=%d "
            "created=%d updated=%d",
            project_id,
            final_status.value,
            result.assets_discovered,
            result.assets_created,
            result.assets_updated,
        )
        return result
