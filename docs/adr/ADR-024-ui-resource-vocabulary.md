# ADR-024: UI Resource Vocabulary

## Status
Accepted

## Context
Backend resource types use long qualified names (ComputeInstance, ServiceAccount, StaticIPAddress). Displaying these in the Explorer wastes space and breaks the enterprise-SaaS aesthetic. The UI needs a canonical short-name table that is stable and shared across all Explorer views.

## Decision
UI labels are intentionally shorter than backend `AssetType` enum values. The mapping is:

| Backend label | UI display |
|---|---|
| `Project` | `Project` |
| `ComputeInstance` | `VM` |
| `ServiceAccount` | `SA` |
| `StorageBucket` | `Bucket` |
| `CloudSQLInstance` | `SQL` |
| `FirewallRule` | `FW` |
| `StaticIPAddress` | `IP` |
| `LoadBalancer` | `LB` |
| `Subnet` | `Subnet` |
| `VPCNetwork` | `VPC` |
| `GKECluster` | `GKE` |
| `RegionGroup` (presentation) | `Region` |

Backend model names (`AssetType.*`, Neo4j labels, PostgreSQL `asset_type`) are never changed. The translation is purely a presentation layer concern, implemented in `NODE_CONFIG` in `graph-explorer.js`.

## Consequences
The Explorer becomes readable at a glance. Any future resource type must be assigned a ≤6-character UI label before it appears in the Explorer. This table is the canonical reference — if code disagrees with this ADR, the code is wrong.

## Skill Developed
UI vocabulary design: the discipline of choosing short, industry-standard names for cloud resource types in a security platform, and enforcing them via a single translation table rather than ad-hoc strings scattered across components.

## Interview Angle
"Why do your node cards show 'SA' instead of 'ServiceAccount'?" — Because the Explorer is an architecture diagram, not a database viewer. Engineers read SA and VPC fluently; displaying the ORM field name breaks the mental model. The translation table is in `NODE_CONFIG`; the canonical mapping is in ADR-024.
