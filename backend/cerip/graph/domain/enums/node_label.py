from enum import Enum


class NodeLabel(str, Enum):
    PROJECT = "Project"
    COMPUTE_INSTANCE = "ComputeInstance"
    STORAGE_BUCKET = "StorageBucket"
    CLOUD_SQL_INSTANCE = "CloudSQLInstance"
    VPC_NETWORK = "VPCNetwork"
    SUBNET = "Subnet"
    FIREWALL_RULE = "FirewallRule"
    STATIC_IP_ADDRESS = "StaticIPAddress"
    SERVICE_ACCOUNT = "ServiceAccount"
    LOAD_BALANCER = "LoadBalancer"
    GKE_CLUSTER = "GKECluster"
