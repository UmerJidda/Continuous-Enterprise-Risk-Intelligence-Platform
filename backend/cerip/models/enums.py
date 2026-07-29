"""Shared enumeration types used across domain and persistence layers."""

from enum import Enum


class CloudProvider(str, Enum):
    AWS = "aws"
    GCP = "gcp"
    GITHUB = "github"


class AssetType(str, Enum):
    # AWS compute
    EC2_INSTANCE = "ec2_instance"
    LAMBDA_FUNCTION = "lambda_function"
    RDS_INSTANCE = "rds_instance"
    # AWS storage / identity
    S3_BUCKET = "s3_bucket"
    IAM_USER = "iam_user"
    IAM_ROLE = "iam_role"
    IAM_POLICY = "iam_policy"
    # GCP compute / storage
    GCE_INSTANCE = "gce_instance"
    CLOUD_STORAGE_BUCKET = "cloud_storage_bucket"
    GCP_SERVICE_ACCOUNT = "gcp_service_account"
    CLOUD_SQL_INSTANCE = "cloud_sql_instance"
    GCP_VPC_NETWORK = "gcp_vpc_network"
    GCP_SUBNET = "gcp_subnet"
    GCP_FIREWALL_RULE = "gcp_firewall_rule"
    GCP_STATIC_IP = "gcp_static_ip"
    GKE_CLUSTER = "gke_cluster"
    GCP_LOAD_BALANCER = "gcp_load_balancer"
    # Source control / CI
    GITHUB_REPO = "github_repo"
    PIPELINE = "pipeline"


class AssetState(str, Enum):
    ACTIVE = "active"
    DELETED = "deleted"      # confirmed gone from provider
    UNKNOWN = "unknown"      # scan returned no status


class DiscoveryStatus(str, Enum):
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    PARTIAL = "partial"      # completed with non-fatal errors


class ChangeType(str, Enum):
    CREATED = "created"
    UPDATED = "updated"
    DELETED = "deleted"
