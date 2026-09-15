# CERIP Graph Layer — Architecture Reference

This document covers the complete graph bounded context introduced in Phase 2 (v0.7.0 / v0.7.1). It is written at interview quality: every claim is concrete and defensible from memory.

---

## 1. Bounded Context

The graph layer lives entirely in `backend/cerip/graph/` and follows the same hexagonal (ports-and-adapters) pattern as the rest of CERIP.

```
cerip/graph/
├── domain/
│   ├── enums/
│   │   ├── node_label.py          # NodeLabel enum — one value per resource type
│   │   └── relationship_type.py   # RelationshipType enum — 7 edge types
│   ├── models/
│   │   ├── graph_node.py          # GraphNode domain model
│   │   └── graph_relationship.py  # GraphRelationship domain model
│   └── services/                  # (future: domain services)
├── ports/
│   └── graph_repository.py        # GraphRepositoryPort — @runtime_checkable Protocol
├── application/
│   └── services/
│       └── graph_projection_service.py  # Orchestration: project all accounts
├── infrastructure/
│   └── neo4j/
│       ├── neo4j_client.py        # Driver factory (singleton)
│       ├── neo4j_repository.py    # Neo4jGraphRepository implements GraphRepositoryPort
│       ├── cypher_queries.py      # ALL Cypher strings — never in routers or services
│       └── projectors/            # 10 resource projectors (one per GCP type)
└── api/
    └── dtos.py                    # Pydantic DTOs for graph API responses
```

**Dependency rule:** `GraphProjectionService` depends only on `GraphRepositoryPort` (the Protocol). `Neo4jGraphRepository` is injected at startup by `graph_router.py`. Projectors import domain models; they never import SQLAlchemy or FastAPI.

---

## 2. Node Model

### Dual-label convention

Every Neo4j node carries two labels: `:Asset` and a resource-specific label.

```cypher
(:Asset:ComputeInstance { asset_uuid: "...", display_name: "...", ... })
```

- `:Asset` is the cross-type super-label — used for queries that span all resource types (e.g. "find all nodes in project X").
- The resource-specific label (`:ComputeInstance`, `:VPCNetwork`, etc.) supports per-type index lookups.

This is a deliberate contract (ADR-017). Every new resource projector must write both labels. The `upsert_node_query()` function in `cypher_queries.py` enforces this via `MERGE (n:Asset:{label})`.

### `asset_uuid` — the join key

Every node's `asset_uuid` = the PostgreSQL `asset_id` (SHA-256 from `generate_asset_id()`). This is the only key shared between both stores. Neo4j internal IDs are never exposed in any API response (ADR-020).

**Project nodes** are special: they are not stored in PostgreSQL's `assets` table (no rows for the GCP project itself). Their `asset_uuid` uses a synthetic format: `"project:gcp:{project_id}"`. This value is deterministic and stable across projection runs.

### Unique constraint

`CREATE CONSTRAINT asset_uuid_unique ... REQUIRE n.asset_uuid IS UNIQUE` is applied at startup via `setup_constraints_and_indexes()`. A duplicate `asset_uuid` from a concurrent projection run will raise a Cypher error rather than silently creating a duplicate node.

---

## 3. Relationship Vocabulary

Seven relationship types are currently active (ADR-017). All are topology relationships — security semantics (`EXPOSES`, `ATTACK_PATH_COMPONENT`) are deferred to Phase 3+.

| Relationship | Direction | Meaning |
|---|---|---|
| `HOSTED_IN_PROJECT` | `Asset → Project` | This resource belongs to this GCP project |
| `PART_OF_NETWORK` | `Subnet → VPCNetwork` | This subnet is a segment of this VPC |
| `CONNECTED_TO_SUBNET` | `ComputeInstance → Subnet` | This VM's NIC is attached to this subnet |
| `USES_SERVICE_ACCOUNT` | `ComputeInstance → ServiceAccount` | This VM runs as this SA identity |
| `USES_STATIC_IP` | `ComputeInstance → StaticIPAddress` | This VM has this static IP reserved |
| `HAS_FIREWALL_RULE` | `VPCNetwork → FirewallRule` | This firewall rule applies to this VPC |
| `LOAD_BALANCES` | `LoadBalancer → ComputeInstance` | This LB forwards traffic to this backend VM |

All relationship strings are defined in `RelationshipType` enum and are only referenced via that enum. No raw string like `"CONNECTED_TO_SUBNET"` appears outside `cypher_queries.py`.

---

## 4. GraphProjectionService

`GraphProjectionService` is the application-layer orchestrator. It receives `GraphRepositoryPort` and an asset repository port — it never touches a database driver directly.

### Projection algorithm

```
for each account_id:
  1. existing_uuids = repo.get_node_uuids_for_project(account_id)   ← Neo4j
  2. assets = asset_repo.list_assets(account_id=account_id)          ← PostgreSQL
  3. for each asset:
       projector = PROJECTOR_REGISTRY[asset.asset_type]
       node, relationships = projector.project(asset)
       repo.upsert_node(node)           ← MERGE in Neo4j
       for rel in relationships:
           repo.upsert_relationship(rel) ← MERGE in Neo4j
       seen_uuids.add(node.asset_uuid)
  4. stale = existing_uuids - seen_uuids
     for uuid in stale:
         repo.delete_node(uuid)          ← DETACH DELETE in Neo4j
```

**MERGE semantics:** `upsert_node` uses `MERGE ... SET n += $properties` — if the node already exists, only changed properties are written. This makes projection idempotent: running it twice on the same data produces the same graph state.

**Stale deletion:** Any node present in Neo4j from the previous projection run that does not appear in the current PostgreSQL snapshot is deleted with `DETACH DELETE` (removes the node and all its edges). This keeps the graph honest: a deleted GCP resource disappears from the graph within one projection cycle.

### Projector registry

`PROJECTOR_REGISTRY` maps `AssetType` enum values to projector instances. Each projector implements:

```python
def project(self, asset: Asset) -> tuple[GraphNode, list[GraphRelationship]]:
    ...
```

Ten projectors are registered: `ComputeInstance`, `StorageBucket`, `CloudSQLInstance`, `VPCNetwork`, `Subnet`, `FirewallRule`, `StaticIPAddress`, `ServiceAccount`, `GKECluster`, `LoadBalancer`.

### Relationship resolution

Relationships are derived from the `raw_data` dict stored in PostgreSQL during discovery. The discovery normalizers explicitly preserve relationship-critical fields:

| Field | Used by |
|---|---|
| `network_id` | `SubnetProjector` → `PART_OF_NETWORK` to the VPC |
| `subnet_id` | `ComputeInstanceProjector` → `CONNECTED_TO_SUBNET` |
| `vpc_id` | `FirewallRuleProjector` → `HAS_FIREWALL_RULE` to the VPC |
| `service_account` | `ComputeInstanceProjector` → `USES_SERVICE_ACCOUNT` |
| `backend_services` | `LoadBalancerProjector` → `LOAD_BALANCES` |

If a field is missing (e.g. a VM with no explicit service account), the relationship is simply not emitted. The graph is always a conservative undercount of edges — never an overcount.

---

## 5. Cypher discipline

**All Cypher is in `cypher_queries.py`.** No Cypher string may appear in `neo4j_repository.py` (only calls), `graph_router.py`, or projectors. This is enforced by convention and checked in code review.

The only exception is dynamically generated query fragments in `upsert_node_query(label)` and `upsert_relationship_query(rel_type)`, where the label and type are interpolated from enum values (not user input), making f-string interpolation safe.

---

## 6. Presentation Nodes (Graph Explorer)

The Graph Explorer (React frontend) introduces **presentation-only nodes** that exist exclusively in React Flow state. These are deterministically generated from graph DTOs at render time and carry IDs prefixed with `pnode:` (ADR-021 Amendment A/B).

### RegionGroup

When `applyRenderingBudget()` runs, it replaces all `Subnet` nodes with `RegionGroup` cluster cards — one per GCP region. The ID format is `pnode:region:{region-name}`.

**Constraints:**
- Never stored in Neo4j or PostgreSQL
- Never sent to any API endpoint
- Never serialised into URLs or local storage
- Double-click expands to real Subnet nodes from `allNodesRef` (client-side cache, no API call)

The `pnode:` prefix guarantees no UUID collision with real Neo4j nodes (which use SHA-256 hex strings).

---

## 7. Layout Algorithm — `applyRadialLayout`

`applyRadialLayout(nodes, edges)` is a pure function with no external dependencies (Dagre was removed in v0.7.1.3, ADR-021 Amendment B).

### Four-layer layout

| Layer | Nodes | Position |
|---|---|---|
| 0 | Project | Top center `(0, 0)` |
| 1 | VPC nodes | Horizontal row at `y=220`, separation capped at `min(340, 1100/(n-1))` |
| 2 | RegionGroup clusters | Downward semicircle (20°–160°) below each VPC, radius 200px |
| 3 | Compute/LB/GKE | Tight fan (20°–160°) below each RegionGroup, radius 160px |

### VPC separation cap

`vpcSep = Math.min(340, 1100 / (vpcs.length - 1))`

This bounds VPC spread so that a project with 2 VPCs doesn't produce a 1100px-wide layout that overflows a laptop screen. With 10 VPCs the separation compresses to 122px.

### Center-out ordering (ADR-021 Amendment C)

Within each VPC's RegionGroup semicircle, the busiest region (highest `subnet_count + vm_count + lb_count + gke_count`) is placed at the center angle (≈ 270° in screen coordinates — straight down). Less-populated regions fan outward symmetrically. This makes the dominant infrastructure visually prominent without needing a legend.

### Active region rule

`buildRegionGroups()` only creates a cluster card for regions that have at least one of: `ComputeInstance`, `GKECluster`, `CloudSQLInstance`, `LoadBalancer`, `Subnet`, `StaticIPAddress`. Assets with `region === 'global'` or no region are attached directly to the Project or VPC node. This prevents empty placeholder clusters for regions the project hasn't deployed into.

---

## 8. Rendering Budget (ADR-021)

The Graph Explorer never renders the full project graph on initial load.

| Metric | Value |
|---|---|
| Initial node budget | 20–30 nodes |
| Expanded mode budget | 50–80 nodes |
| Full graph (cached) | 243+ nodes for a real GCP project |

The full graph is fetched once via `GET /api/v1/graph/project/{id}` and stored in `allNodesRef` / `allEdgesRef`. The budget filter (`applyRenderingBudget`) then selects which nodes to pass to React Flow. Expansions promote nodes from the hidden set into the visible set — no additional round-trips for already-fetched data.

**Always visible in Topology mode:** `Project`, `VPCNetwork`, `RegionGroup` (presentation), `LoadBalancer`, `GKECluster`, and first-layer `ComputeInstance` nodes (those with a `CONNECTED_TO_SUBNET` edge to a visible Subnet).

**Hidden until expanded:** `FirewallRule`, `ServiceAccount`, `StaticIPAddress`, `StorageBucket`, `CloudSQLInstance`, individual `Subnet` nodes (hidden behind RegionGroup).

---

## 9. Graph API Endpoints

All endpoints live under `GET /api/v1/graph/` and return 503 if `NEO4J_URI` is not configured.

| Endpoint | Description |
|---|---|
| `POST /project` | Trigger graph projection for all accounts (or one account) |
| `GET /health` | Neo4j connectivity check |
| `GET /stats` | Node/relationship counts and label distribution |
| `GET /summary` | Aggregated summary: projects, assets, relationships, resource_types |
| `GET /projects` | List all project nodes with asset count |
| `GET /project/{project_id}` | Full graph for one project (all nodes + relationships) |
| `GET /neighbors/{asset_uuid}` | Center node + all direct neighbors + connecting edges |
| `GET /node/{asset_uuid}` | Single node by UUID |
| `GET /search?q=...` | Full-text search across display_name, resource_type, project_id |

The `{asset_uuid:path}` path parameter type is used to allow UUIDs that contain colons (project nodes use `project:gcp:{id}`).

---

## Interview Angle

**"Why do you have two databases?"**

PostgreSQL is the source of truth for raw discovery payloads, asset history, and discovery run metadata. Neo4j is authoritative for asset relationships and graph traversal. The separation exists because the question "which VMs can reach which Cloud SQL instances across all VPCs, transitively?" is a 7-line Cypher query and an 80-line PostgreSQL recursive CTE. The join key is `asset_uuid` — the SHA-256 identity stable across both stores.

**"What happens if Neo4j goes down?"**

Discovery still runs. PostgreSQL still records every asset. The graph explorer returns 503 when `NEO4J_URI` is not configured — it degrades gracefully. Re-running projection (`POST /api/v1/graph/project`) rebuilds the full graph from PostgreSQL at any time.

**"How do you keep the graph current?"**

Every successful discovery run calls `GraphProjectionService.project_account()` automatically. The service compares the current Neo4j node set against the PostgreSQL snapshot and issues DETACH DELETE for any stale node. The graph converges to PostgreSQL within one projection cycle after any GCP change.
