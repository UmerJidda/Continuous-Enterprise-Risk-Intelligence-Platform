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


@dataclass(frozen=True)
class RawStorageBucket:
    bucket_id: str      # globally unique bucket name
    name: str
    project_id: str
    location: str       # e.g. "US-EAST1" or "US" for multi-region
    storage_class: str  # STANDARD, NEARLINE, COLDLINE, ARCHIVE
    public_access: bool # true if allUsers or allAuthenticatedUsers has any role
    labels: dict[str, str] = field(default_factory=dict)
    raw: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class RawCloudSQLInstance:
    instance_id: str    # e.g. "my-db-instance"
    name: str
    project_id: str
    region: str
    database_version: str  # e.g. "POSTGRES_14"
    tier: str              # machine tier
    state: str             # RUNNABLE, SUSPENDED, etc.
    public_ip: bool        # true if ipAddresses contains PRIMARY type
    backup_enabled: bool
    labels: dict[str, str] = field(default_factory=dict)
    raw: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class RawVPCNetwork:
    network_id: str     # numeric GCP resource ID
    name: str
    project_id: str
    auto_create_subnetworks: bool
    routing_mode: str   # REGIONAL or GLOBAL
    raw: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class RawSubnet:
    subnet_id: str      # numeric ID
    name: str
    project_id: str
    region: str
    ip_cidr_range: str
    network: str        # full URL of parent VPC network
    private_ip_google_access: bool
    raw: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class RawFirewallRule:
    rule_id: str        # numeric ID
    name: str
    project_id: str
    direction: str      # INGRESS or EGRESS
    priority: int
    network: str        # full URL of parent VPC
    disabled: bool
    allows: list[dict[str, Any]] = field(default_factory=list)  # [{IPProtocol, ports}]
    target_tags: list[str] = field(default_factory=list)
    source_ranges: list[str] = field(default_factory=list)
    raw: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class RawStaticIP:
    address_id: str     # numeric ID
    name: str
    project_id: str
    region: str         # empty string for global addresses
    address: str        # the IP string e.g. "34.1.2.3"
    status: str         # RESERVED, IN_USE
    address_type: str   # EXTERNAL, INTERNAL
    subnetwork: str     # URL or empty
    raw: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class RawServiceAccount:
    unique_id: str      # numeric unique ID
    email: str          # projects/P/serviceAccounts/EMAIL
    display_name: str
    project_id: str
    disabled: bool
    raw: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class RawGKECluster:
    cluster_id: str     # numeric ID (from cluster.id field)
    name: str
    project_id: str
    location: str       # zone or region
    status: str         # RUNNING, PROVISIONING, etc.
    node_count: int
    master_version: str
    autopilot: bool
    private_cluster: bool
    raw: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class RawLoadBalancer:
    url_map_id: str     # numeric ID of the urlMap resource
    name: str
    project_id: str
    # HTTP(S) LBs are global
    raw: dict[str, Any] = field(default_factory=dict)
