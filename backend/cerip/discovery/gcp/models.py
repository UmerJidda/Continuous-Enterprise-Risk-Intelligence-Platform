"""
Raw GCP data models — provider-side representations before normalization.

These are plain dataclasses that mirror the fields CERIP extracts from the
Compute Engine API response.  They carry no CERIP domain concepts (no
asset_id, no ChangeType) and no SQLAlchemy dependencies.

Why a separate models layer rather than passing dicts?
  - Type safety: the collector returns List[RawComputeInstance], not List[Any].
  - Normalizer tests can construct RawComputeInstance objects directly without
    building full GCP API response dicts.
  - The boundary between collector (raw GCP data) and normalizer (CERIP domain)
    is explicit — if the GCP API shape changes, only this file and the collector
    need updating.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class RawComputeInstance:
    """
    Minimal projection of a GCP Compute Engine instance as returned by the
    instances.aggregatedList API.

    Fields:
        instance_id   GCP numeric resource ID (stable across renames).
        name          Human-readable instance name.
        zone          Fully-qualified zone URL, e.g.
                      "https://www.googleapis.com/compute/v1/projects/my-project/zones/us-central1-a"
                      or short form "us-central1-a".
        project_id    GCP project that owns this instance.
        status        GCP lifecycle status: RUNNING, TERMINATED, STAGING, etc.
        machine_type  Machine type URL or short name, e.g. "n1-standard-1".
        network_interfaces  Raw list of networkInterface dicts from the API.
        labels        Instance labels (key-value metadata).
        tags          Network tags (list of strings).
        raw           Full API response dict — stored as metadata for later
                      enrichment without re-querying the API.
    """

    instance_id: str
    name: str
    zone: str
    project_id: str
    status: str
    machine_type: str = ""
    network_interfaces: list[dict[str, Any]] = field(default_factory=list)
    labels: dict[str, str] = field(default_factory=dict)
    tags: list[str] = field(default_factory=list)
    raw: dict[str, Any] = field(default_factory=dict)
