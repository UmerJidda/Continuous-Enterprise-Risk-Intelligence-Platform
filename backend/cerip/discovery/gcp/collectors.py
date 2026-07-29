"""
GCP Multi-Resource Collectors — v0.6.0.

Each collector follows the same pattern as ComputeInstanceCollector:
  - Constructor takes GCPAuthenticator
  - collect(project_id) returns a typed list of Raw* models
  - googleapiclient import is deferred inside try/except
  - Raises GCPCollectorError on any failure

All collectors are collected in this single module to keep the file tree simple.
A per-resource split can be introduced when lines-per-file becomes unwieldy.
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from cerip.discovery.gcp.models import (
    RawCloudSQLInstance,
    RawFirewallRule,
    RawGKECluster,
    RawLoadBalancer,
    RawServiceAccount,
    RawStaticIP,
    RawStorageBucket,
    RawSubnet,
    RawVPCNetwork,
)

if TYPE_CHECKING:
    from cerip.discovery.gcp.auth import GCPAuthenticator

logger = logging.getLogger(__name__)


class GCPCollectorError(RuntimeError):
    """Raised when any GCP API collection fails."""


# Backwards-compat alias so existing imports of ComputeCollectorError still work.
ComputeCollectorError = GCPCollectorError


# ---------------------------------------------------------------------------
# Storage
# ---------------------------------------------------------------------------


class StorageBucketCollector:
    """Collects Cloud Storage buckets for a GCP project."""

    def __init__(self, authenticator: "GCPAuthenticator") -> None:
        self._auth = authenticator

    def collect(self, project_id: str) -> list[RawStorageBucket]:
        try:
            from googleapiclient import discovery as gcp_discovery  # type: ignore[import]
            from googleapiclient.errors import HttpError  # type: ignore[import]
        except ImportError as exc:
            raise GCPCollectorError(
                "google-api-python-client is not installed."
            ) from exc

        try:
            service = gcp_discovery.build(
                "storage",
                "v1",
                credentials=self._auth.credentials,
                cache_discovery=False,
            )
            buckets: list[RawStorageBucket] = []
            request = service.buckets().list(project=project_id)
            while request is not None:
                response = request.execute()
                for item in response.get("items", []):
                    name = item.get("name", "")
                    public_access = self._check_public_access(service, name)
                    buckets.append(
                        RawStorageBucket(
                            bucket_id=name,
                            name=name,
                            project_id=project_id,
                            location=item.get("location", ""),
                            storage_class=item.get("storageClass", ""),
                            public_access=public_access,
                            labels=item.get("labels", {}),
                            raw=item,
                        )
                    )
                next_token = response.get("nextPageToken", "")
                if next_token:
                    request = service.buckets().list(
                        project=project_id, pageToken=next_token
                    )
                else:
                    request = None
            logger.info(
                "Collected %d Cloud Storage bucket(s) from project %r",
                len(buckets),
                project_id,
            )
            return buckets
        except GCPCollectorError:
            raise
        except Exception as exc:  # noqa: BLE001
            raise GCPCollectorError(
                f"Failed to collect Cloud Storage buckets for project {project_id!r}: {exc}"
            ) from exc

    def _check_public_access(self, service: object, bucket_name: str) -> bool:
        """Return True if allUsers or allAuthenticatedUsers has any IAM binding."""
        try:
            policy = service.buckets().getIamPolicy(bucket=bucket_name).execute()  # type: ignore[attr-defined]
            for binding in policy.get("bindings", []):
                members = binding.get("members", [])
                if "allUsers" in members or "allAuthenticatedUsers" in members:
                    return True
        except Exception:  # noqa: BLE001
            # If we can't read the IAM policy, assume not public (fail safe)
            pass
        return False


# ---------------------------------------------------------------------------
# Cloud SQL
# ---------------------------------------------------------------------------


class CloudSQLCollector:
    """Collects Cloud SQL instances for a GCP project."""

    def __init__(self, authenticator: "GCPAuthenticator") -> None:
        self._auth = authenticator

    def collect(self, project_id: str) -> list[RawCloudSQLInstance]:
        try:
            from googleapiclient import discovery as gcp_discovery  # type: ignore[import]
            from googleapiclient.errors import HttpError  # type: ignore[import]
        except ImportError as exc:
            raise GCPCollectorError(
                "google-api-python-client is not installed."
            ) from exc

        try:
            service = gcp_discovery.build(
                "sqladmin",
                "v1beta4",
                credentials=self._auth.credentials,
                cache_discovery=False,
            )
            instances: list[RawCloudSQLInstance] = []
            request = service.instances().list(project=project_id)
            while request is not None:
                response = request.execute()
                for item in response.get("items", []):
                    public_ip = any(
                        addr.get("type") == "PRIMARY"
                        for addr in item.get("ipAddresses", [])
                    )
                    backup_enabled = (
                        item.get("settings", {})
                        .get("backupConfiguration", {})
                        .get("enabled", False)
                    )
                    instances.append(
                        RawCloudSQLInstance(
                            instance_id=item.get("name", ""),
                            name=item.get("name", ""),
                            project_id=project_id,
                            region=item.get("region", ""),
                            database_version=item.get("databaseVersion", ""),
                            tier=item.get("settings", {}).get("tier", ""),
                            state=item.get("state", "UNKNOWN"),
                            public_ip=public_ip,
                            backup_enabled=backup_enabled,
                            labels=item.get("settings", {}).get("userLabels", {}),
                            raw=item,
                        )
                    )
                next_token = response.get("nextPageToken", "")
                if next_token:
                    request = service.instances().list(
                        project=project_id, pageToken=next_token
                    )
                else:
                    request = None
            logger.info(
                "Collected %d Cloud SQL instance(s) from project %r",
                len(instances),
                project_id,
            )
            return instances
        except GCPCollectorError:
            raise
        except Exception as exc:  # noqa: BLE001
            raise GCPCollectorError(
                f"Failed to collect Cloud SQL instances for project {project_id!r}: {exc}"
            ) from exc


# ---------------------------------------------------------------------------
# VPC Networks
# ---------------------------------------------------------------------------


class VPCNetworkCollector:
    """Collects VPC networks for a GCP project."""

    def __init__(self, authenticator: "GCPAuthenticator") -> None:
        self._auth = authenticator

    def collect(self, project_id: str) -> list[RawVPCNetwork]:
        try:
            from googleapiclient import discovery as gcp_discovery  # type: ignore[import]
            from googleapiclient.errors import HttpError  # type: ignore[import]
        except ImportError as exc:
            raise GCPCollectorError(
                "google-api-python-client is not installed."
            ) from exc

        try:
            service = gcp_discovery.build(
                "compute",
                "v1",
                credentials=self._auth.credentials,
                cache_discovery=False,
            )
            networks: list[RawVPCNetwork] = []
            request = service.networks().list(project=project_id)
            while request is not None:
                response = request.execute()
                for item in response.get("items", []):
                    routing_config = item.get("routingConfig", {})
                    networks.append(
                        RawVPCNetwork(
                            network_id=str(item.get("id", "")),
                            name=item.get("name", ""),
                            project_id=project_id,
                            auto_create_subnetworks=item.get("autoCreateSubnetworks", False),
                            routing_mode=routing_config.get("routingMode", "REGIONAL"),
                            raw=item,
                        )
                    )
                next_token = response.get("nextPageToken", "")
                if next_token:
                    request = service.networks().list(
                        project=project_id, pageToken=next_token
                    )
                else:
                    request = None
            logger.info(
                "Collected %d VPC network(s) from project %r",
                len(networks),
                project_id,
            )
            return networks
        except GCPCollectorError:
            raise
        except Exception as exc:  # noqa: BLE001
            raise GCPCollectorError(
                f"Failed to collect VPC networks for project {project_id!r}: {exc}"
            ) from exc


# ---------------------------------------------------------------------------
# Subnets
# ---------------------------------------------------------------------------


class SubnetCollector:
    """Collects subnets for a GCP project via aggregatedList."""

    def __init__(self, authenticator: "GCPAuthenticator") -> None:
        self._auth = authenticator

    def collect(self, project_id: str) -> list[RawSubnet]:
        try:
            from googleapiclient import discovery as gcp_discovery  # type: ignore[import]
            from googleapiclient.errors import HttpError  # type: ignore[import]
        except ImportError as exc:
            raise GCPCollectorError(
                "google-api-python-client is not installed."
            ) from exc

        try:
            service = gcp_discovery.build(
                "compute",
                "v1",
                credentials=self._auth.credentials,
                cache_discovery=False,
            )
            subnets: list[RawSubnet] = []
            request = service.subnetworks().aggregatedList(project=project_id)
            while request is not None:
                response = request.execute()
                region_map: dict = response.get("items", {})
                for _region_key, region_data in region_map.items():
                    for item in region_data.get("subnetworks", []):
                        # Extract short region name from the region URL
                        region_url = item.get("region", "")
                        region = region_url.rsplit("/", 1)[-1] if "/" in region_url else region_url
                        subnets.append(
                            RawSubnet(
                                subnet_id=str(item.get("id", "")),
                                name=item.get("name", ""),
                                project_id=project_id,
                                region=region,
                                ip_cidr_range=item.get("ipCidrRange", ""),
                                network=item.get("network", ""),
                                private_ip_google_access=item.get("privateIpGoogleAccess", False),
                                raw=item,
                            )
                        )
                next_token = response.get("nextPageToken", "")
                if next_token:
                    request = service.subnetworks().aggregatedList(
                        project=project_id, pageToken=next_token
                    )
                else:
                    request = None
            logger.info(
                "Collected %d subnet(s) from project %r",
                len(subnets),
                project_id,
            )
            return subnets
        except GCPCollectorError:
            raise
        except Exception as exc:  # noqa: BLE001
            raise GCPCollectorError(
                f"Failed to collect subnets for project {project_id!r}: {exc}"
            ) from exc


# ---------------------------------------------------------------------------
# Firewall Rules
# ---------------------------------------------------------------------------


class FirewallCollector:
    """Collects VPC firewall rules for a GCP project."""

    def __init__(self, authenticator: "GCPAuthenticator") -> None:
        self._auth = authenticator

    def collect(self, project_id: str) -> list[RawFirewallRule]:
        try:
            from googleapiclient import discovery as gcp_discovery  # type: ignore[import]
            from googleapiclient.errors import HttpError  # type: ignore[import]
        except ImportError as exc:
            raise GCPCollectorError(
                "google-api-python-client is not installed."
            ) from exc

        try:
            service = gcp_discovery.build(
                "compute",
                "v1",
                credentials=self._auth.credentials,
                cache_discovery=False,
            )
            rules: list[RawFirewallRule] = []
            request = service.firewalls().list(project=project_id)
            while request is not None:
                response = request.execute()
                for item in response.get("items", []):
                    rules.append(
                        RawFirewallRule(
                            rule_id=str(item.get("id", "")),
                            name=item.get("name", ""),
                            project_id=project_id,
                            direction=item.get("direction", "INGRESS"),
                            priority=item.get("priority", 1000),
                            network=item.get("network", ""),
                            disabled=item.get("disabled", False),
                            allows=item.get("allowed", []),
                            target_tags=item.get("targetTags", []),
                            source_ranges=item.get("sourceRanges", []),
                            raw=item,
                        )
                    )
                next_token = response.get("nextPageToken", "")
                if next_token:
                    request = service.firewalls().list(
                        project=project_id, pageToken=next_token
                    )
                else:
                    request = None
            logger.info(
                "Collected %d firewall rule(s) from project %r",
                len(rules),
                project_id,
            )
            return rules
        except GCPCollectorError:
            raise
        except Exception as exc:  # noqa: BLE001
            raise GCPCollectorError(
                f"Failed to collect firewall rules for project {project_id!r}: {exc}"
            ) from exc


# ---------------------------------------------------------------------------
# Static IPs
# ---------------------------------------------------------------------------


class StaticIPCollector:
    """Collects static IP addresses (regional + global) for a GCP project."""

    def __init__(self, authenticator: "GCPAuthenticator") -> None:
        self._auth = authenticator

    def collect(self, project_id: str) -> list[RawStaticIP]:
        try:
            from googleapiclient import discovery as gcp_discovery  # type: ignore[import]
            from googleapiclient.errors import HttpError  # type: ignore[import]
        except ImportError as exc:
            raise GCPCollectorError(
                "google-api-python-client is not installed."
            ) from exc

        try:
            service = gcp_discovery.build(
                "compute",
                "v1",
                credentials=self._auth.credentials,
                cache_discovery=False,
            )
            addresses: list[RawStaticIP] = []

            # Regional addresses via aggregatedList
            request = service.addresses().aggregatedList(project=project_id)
            while request is not None:
                response = request.execute()
                region_map: dict = response.get("items", {})
                for _region_key, region_data in region_map.items():
                    for item in region_data.get("addresses", []):
                        region_url = item.get("region", "")
                        region = region_url.rsplit("/", 1)[-1] if "/" in region_url else region_url
                        addresses.append(
                            RawStaticIP(
                                address_id=str(item.get("id", "")),
                                name=item.get("name", ""),
                                project_id=project_id,
                                region=region,
                                address=item.get("address", ""),
                                status=item.get("status", ""),
                                address_type=item.get("addressType", "EXTERNAL"),
                                subnetwork=item.get("subnetwork", ""),
                                raw=item,
                            )
                        )
                next_token = response.get("nextPageToken", "")
                if next_token:
                    request = service.addresses().aggregatedList(
                        project=project_id, pageToken=next_token
                    )
                else:
                    request = None

            # Global addresses
            global_request = service.globalAddresses().list(project=project_id)
            while global_request is not None:
                response = global_request.execute()
                for item in response.get("items", []):
                    addresses.append(
                        RawStaticIP(
                            address_id=str(item.get("id", "")),
                            name=item.get("name", ""),
                            project_id=project_id,
                            region="global",
                            address=item.get("address", ""),
                            status=item.get("status", ""),
                            address_type=item.get("addressType", "EXTERNAL"),
                            subnetwork=item.get("subnetwork", ""),
                            raw=item,
                        )
                    )
                next_token = response.get("nextPageToken", "")
                if next_token:
                    global_request = service.globalAddresses().list(
                        project=project_id, pageToken=next_token
                    )
                else:
                    global_request = None

            logger.info(
                "Collected %d static IP(s) from project %r",
                len(addresses),
                project_id,
            )
            return addresses
        except GCPCollectorError:
            raise
        except Exception as exc:  # noqa: BLE001
            raise GCPCollectorError(
                f"Failed to collect static IPs for project {project_id!r}: {exc}"
            ) from exc


# ---------------------------------------------------------------------------
# Service Accounts
# ---------------------------------------------------------------------------


class ServiceAccountCollector:
    """Collects IAM service accounts for a GCP project."""

    def __init__(self, authenticator: "GCPAuthenticator") -> None:
        self._auth = authenticator

    def collect(self, project_id: str) -> list[RawServiceAccount]:
        try:
            from googleapiclient import discovery as gcp_discovery  # type: ignore[import]
            from googleapiclient.errors import HttpError  # type: ignore[import]
        except ImportError as exc:
            raise GCPCollectorError(
                "google-api-python-client is not installed."
            ) from exc

        try:
            service = gcp_discovery.build(
                "iam",
                "v1",
                credentials=self._auth.credentials,
                cache_discovery=False,
            )
            accounts: list[RawServiceAccount] = []
            name = f"projects/{project_id}"
            request = service.projects().serviceAccounts().list(name=name)
            while request is not None:
                response = request.execute()
                for item in response.get("accounts", []):
                    accounts.append(
                        RawServiceAccount(
                            unique_id=item.get("uniqueId", ""),
                            email=item.get("email", ""),
                            display_name=item.get("displayName", ""),
                            project_id=project_id,
                            disabled=item.get("disabled", False),
                            raw=item,
                        )
                    )
                next_token = response.get("nextPageToken", "")
                if next_token:
                    request = service.projects().serviceAccounts().list(
                        name=name, pageToken=next_token
                    )
                else:
                    request = None
            logger.info(
                "Collected %d service account(s) from project %r",
                len(accounts),
                project_id,
            )
            return accounts
        except GCPCollectorError:
            raise
        except Exception as exc:  # noqa: BLE001
            raise GCPCollectorError(
                f"Failed to collect service accounts for project {project_id!r}: {exc}"
            ) from exc


# ---------------------------------------------------------------------------
# GKE Clusters
# ---------------------------------------------------------------------------


class GKEClusterCollector:
    """Collects GKE clusters for a GCP project (all locations)."""

    def __init__(self, authenticator: "GCPAuthenticator") -> None:
        self._auth = authenticator

    def collect(self, project_id: str) -> list[RawGKECluster]:
        try:
            from googleapiclient import discovery as gcp_discovery  # type: ignore[import]
            from googleapiclient.errors import HttpError  # type: ignore[import]
        except ImportError as exc:
            raise GCPCollectorError(
                "google-api-python-client is not installed."
            ) from exc

        try:
            service = gcp_discovery.build(
                "container",
                "v1",
                credentials=self._auth.credentials,
                cache_discovery=False,
            )
            parent = f"projects/{project_id}/locations/-"
            response = service.projects().locations().clusters().list(parent=parent).execute()
            clusters: list[RawGKECluster] = []
            for item in response.get("clusters", []):
                autopilot = item.get("autopilot", {}).get("enabled", False)
                private_cluster = item.get("privateClusterConfig", {}).get(
                    "enablePrivateNodes", False
                )
                node_count = item.get("currentNodeCount", 0)
                clusters.append(
                    RawGKECluster(
                        cluster_id=str(item.get("id", item.get("name", ""))),
                        name=item.get("name", ""),
                        project_id=project_id,
                        location=item.get("location", ""),
                        status=item.get("status", "UNKNOWN"),
                        node_count=node_count,
                        master_version=item.get("currentMasterVersion", ""),
                        autopilot=autopilot,
                        private_cluster=private_cluster,
                        raw=item,
                    )
                )
            logger.info(
                "Collected %d GKE cluster(s) from project %r",
                len(clusters),
                project_id,
            )
            return clusters
        except GCPCollectorError:
            raise
        except Exception as exc:  # noqa: BLE001
            raise GCPCollectorError(
                f"Failed to collect GKE clusters for project {project_id!r}: {exc}"
            ) from exc


# ---------------------------------------------------------------------------
# Load Balancers (URL Maps as proxy for HTTP(S) LBs)
# ---------------------------------------------------------------------------


class LoadBalancerCollector:
    """Collects global HTTP(S) load balancers (urlMaps) for a GCP project."""

    def __init__(self, authenticator: "GCPAuthenticator") -> None:
        self._auth = authenticator

    def collect(self, project_id: str) -> list[RawLoadBalancer]:
        try:
            from googleapiclient import discovery as gcp_discovery  # type: ignore[import]
            from googleapiclient.errors import HttpError  # type: ignore[import]
        except ImportError as exc:
            raise GCPCollectorError(
                "google-api-python-client is not installed."
            ) from exc

        try:
            service = gcp_discovery.build(
                "compute",
                "v1",
                credentials=self._auth.credentials,
                cache_discovery=False,
            )
            lbs: list[RawLoadBalancer] = []
            request = service.urlMaps().list(project=project_id)
            while request is not None:
                response = request.execute()
                for item in response.get("items", []):
                    lbs.append(
                        RawLoadBalancer(
                            url_map_id=str(item.get("id", "")),
                            name=item.get("name", ""),
                            project_id=project_id,
                            raw=item,
                        )
                    )
                next_token = response.get("nextPageToken", "")
                if next_token:
                    request = service.urlMaps().list(
                        project=project_id, pageToken=next_token
                    )
                else:
                    request = None
            logger.info(
                "Collected %d load balancer(s) from project %r",
                len(lbs),
                project_id,
            )
            return lbs
        except GCPCollectorError:
            raise
        except Exception as exc:  # noqa: BLE001
            raise GCPCollectorError(
                f"Failed to collect load balancers for project {project_id!r}: {exc}"
            ) from exc
