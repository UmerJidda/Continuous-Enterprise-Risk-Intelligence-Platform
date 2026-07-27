"""
GCP Compute Engine Collector — Task 2.

Responsibility: enumerate Compute Engine instances for a given GCP project
and return raw RawComputeInstance records.

No persistence, no asset identity, no inventory logic here.

Why instances.aggregatedList instead of per-zone list?
  - A project can have instances in dozens of zones. aggregatedList returns
    all zones in a single paginated response stream — one API call tree
    instead of N zone-specific calls.
  - The tradeoff: slightly larger response payload, but far fewer round trips
    and no need to enumerate available zones first.

Pagination: the GCP REST API returns a nextPageToken when a response is
truncated. The collector loops until nextPageToken is absent (empty string
or missing key), guaranteeing all instances are returned even for projects
with >500 instances per response page.
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from cerip.discovery.gcp.models import RawComputeInstance

if TYPE_CHECKING:
    from cerip.discovery.gcp.auth import GCPAuthenticator

logger = logging.getLogger(__name__)


class ComputeInstanceCollector:
    """
    Fetches all Compute Engine instances across all zones for a GCP project.

    The collector is stateless between calls — pass a project_id to collect()
    each time.  A single GCPAuthenticator is reused across multiple collect()
    calls so token refresh is handled once, not per call.
    """

    def __init__(self, authenticator: "GCPAuthenticator") -> None:
        self._auth = authenticator

    def collect(self, project_id: str) -> list[RawComputeInstance]:
        """
        Return all Compute Engine instances in the given project.

        Args:
            project_id: GCP project identifier (e.g. "my-project-123").

        Returns:
            List of RawComputeInstance; empty list if the project has no instances.

        Raises:
            ComputeCollectorError: if the GCP API call fails.
        """
        if not project_id or not project_id.strip():
            raise ValueError("project_id must not be empty")

        try:
            from googleapiclient import discovery as gcp_discovery  # type: ignore[import]
            from googleapiclient.errors import HttpError  # type: ignore[import]
        except ImportError as exc:
            raise ComputeCollectorError(
                "google-api-python-client is not installed. "
                "Add 'google-api-python-client' to requirements.txt."
            ) from exc

        try:
            service = gcp_discovery.build(
                "compute",
                "v1",
                credentials=self._auth.credentials,
                cache_discovery=False,
            )
            return self._paginate(service, project_id)
        except Exception as exc:  # noqa: BLE001
            # Wrap any GCP API error so callers get a consistent exception type.
            raise ComputeCollectorError(
                f"Failed to collect Compute Engine instances for project "
                f"{project_id!r}: {exc}"
            ) from exc

    # ------------------------------------------------------------------
    # Private helpers
    # ------------------------------------------------------------------

    def _paginate(self, service: object, project_id: str) -> list[RawComputeInstance]:
        """
        Walk all pages of instances.aggregatedList.

        The aggregatedList response is a dict keyed by zone URL
        (e.g. "zones/us-central1-a"), each containing an "instances" list.
        Zones with no instances are present with a "warning" key instead.
        """
        instances: list[RawComputeInstance] = []
        request = service.instances().aggregatedList(project=project_id)  # type: ignore[attr-defined]

        while request is not None:
            response = request.execute()
            zone_map: dict = response.get("items", {})

            for zone_key, zone_data in zone_map.items():
                raw_instances = zone_data.get("instances", [])
                for raw in raw_instances:
                    instances.append(_parse_instance(raw, project_id))

            next_token = response.get("nextPageToken", "")
            if next_token:
                request = service.instances().aggregatedList(  # type: ignore[attr-defined]
                    project=project_id, pageToken=next_token
                )
            else:
                request = None

        logger.info(
            "Collected %d Compute Engine instance(s) from project %r",
            len(instances),
            project_id,
        )
        return instances


def _parse_instance(raw: dict, project_id: str) -> RawComputeInstance:
    """
    Extract the CERIP-relevant fields from a raw GCP instance dict.

    The instance_id is the GCP numeric resource ID (raw["id"]), which is
    stable across renames.  We prefer it over the name as native_id because
    renaming an instance would otherwise create a phantom new asset.
    """
    # Zone URL → short name: ".../zones/us-central1-a" → "us-central1-a"
    zone_url: str = raw.get("zone", "")
    zone = zone_url.rsplit("/", 1)[-1] if "/" in zone_url else zone_url

    # Labels come as a dict; tags are nested under "items"
    labels: dict[str, str] = raw.get("labels", {})
    tags: list[str] = raw.get("tags", {}).get("items", [])

    return RawComputeInstance(
        instance_id=str(raw.get("id", "")),
        name=raw.get("name", ""),
        zone=zone,
        project_id=project_id,
        status=raw.get("status", "UNKNOWN"),
        machine_type=raw.get("machineType", "").rsplit("/", 1)[-1],
        network_interfaces=raw.get("networkInterfaces", []),
        labels=labels,
        tags=tags,
        raw=raw,
    )


class ComputeCollectorError(RuntimeError):
    """Raised when the Compute Engine API call fails."""
