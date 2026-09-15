# ADR-021: Graph Explorer Rendering Budget

## Status
Accepted

## Context

The Neo4j graph for a single GCP project already contains 243 nodes and 263 relationships after one discovery run. A production enterprise project — with multiple VPCs, dozens of subnets, hundreds of compute instances, and thousands of service account bindings — can reach tens of thousands of nodes. Rendering all of them simultaneously in a browser-side graph visualisation is not viable: ReactFlow's DOM rendering degrades above ~500 nodes, the resulting "spaghetti graph" is unreadable to a human, and the initial page load time scales with graph size rather than remaining constant.

Two failure modes drove this ADR:

1. **Graph completeness as a default.** If the explorer renders every node it receives, it becomes a graph dump rather than an exploration tool. Engineers investigating a specific compute instance do not need to see all 40 Cloud SQL nodes simultaneously; they need the path from that instance outward.

2. **Absence of a defined budget means implicit growth.** Without a documented maximum, each new resource type added to the discovery pipeline implicitly adds its count to the initial render. A rule written now prevents that drift — the explorer stays readable regardless of how many resource types are added.

The budget decision must be made once and locked before the explorer's interaction patterns (expansion, collapse, search centering) are finalised, because those patterns depend on the initial state being small and navigable.

## Options Considered

1. **Render all nodes, rely on filtering to reduce clutter.** Pros: no information hidden by default; cons: initial load is unreadable for non-trivial projects; filter toggles are not a substitute for a legible starting view. Discarded.

2. **Server-side budget — backend returns only budget nodes.** Pros: minimal data over the wire; cons: requires a dedicated "budget query" API that must be maintained and versioned; filters applied server-side make client-side expansion harder (the client doesn't know what was omitted). Discarded.

3. **Client-side budget applied to full project graph (chosen).** Backend returns all nodes and relationships for the project in one call. The client receives the full graph, stores it in memory, and applies a budget filter before layout and render. Expansions consult the in-memory graph first (no additional network call needed for nodes already fetched), falling back to the `/neighbors/{uuid}` API for nodes outside the initial project fetch. This separates the data contract (stable full-graph API) from the rendering policy (client-side, tunable without API changes).

## Decision

**The Graph Explorer never renders an entire enterprise graph by default.**

**Initial rendering budget: 20–30 nodes.**

The client applies the following filter to the full project graph before running Dagre layout:

| Node type | Initial visibility |
|---|---|
| Project | Always (1 node) |
| VPCNetwork | All |
| Subnet | All |
| LoadBalancer | All |
| GKECluster | All |
| ComputeInstance | Only those connected to a visible Subnet via `CONNECTED_TO_SUBNET` |
| FirewallRule | Hidden — revealed when VPC is expanded |
| ServiceAccount | Hidden — revealed when a VM is expanded |
| StaticIPAddress | Hidden — revealed when VM/LB is expanded |
| StorageBucket | Hidden — revealed when explicitly requested |
| CloudSQLInstance | Hidden — revealed when explicitly requested |

**Expansion is lazy and idempotent.** Double-clicking a node fetches its neighbors and adds only those not already visible. Re-expanding a node that has already been expanded is a no-op.

**User positions are preserved.** Dagre layout runs only on initial load and on explicit "Reset Layout" toolbar action. Expansions append nodes around the expanded node using radial positioning; they do not reflow the existing graph.

**The full project graph is stored client-side in refs** (`allNodesRef`, `allEdgesRef`) after the initial fetch, so expansions of budget-hidden nodes that are already in the fetched data require no additional network calls.

## Consequences

### This enables:
- Readable initial state for any project size — the 20–30 node budget is constant regardless of whether the project has 50 or 50,000 assets
- Fast initial render — only budget nodes are passed to ReactFlow's layout and render pipeline
- Incremental investigation — an engineer drills into specific infrastructure by expanding what they care about, rather than filtering down from a 243-node mess
- Stable API contract — the backend `/project/{id}` endpoint returns the full graph; rendering policy lives entirely in the client

### This makes harder:
- Discovering hidden assets without knowing to look for them — a user who doesn't know Cloud SQL instances exist will not see them until they expand a VM or explicitly search
- "Show me everything" use cases — deliberately not a goal; the toolbar "Expand All" button with confirmation handles this for power users

### This explicitly forecloses:
- Auto-rendering all nodes on project load, regardless of count
- Server-side budget queries that would require parallel API versioning
- Re-running Dagre on every expansion (positions would be reset, destroying user navigation state)

---

## Skill Developed

Graph UX design: the ability to define a rendering contract that separates data completeness (what the backend returns) from visual readability (what the client initially renders), and to encode that contract in an ADR so that future engineers understand why the initial graph looks "incomplete" — by design.

## Interview Angle

"Why does your graph explorer only show 20 nodes initially when your Neo4j has 243?"

The answer: enterprise graphs have thousands of nodes. An unfiltered render is a spaghetti diagram, not a tool. The explorer implements a rendering budget: topology roots (Project, VPC, Subnet) plus first-layer compute are always visible. Everything else is lazy-loaded by double-click. The full graph is already in client memory after the initial fetch — expansions just promote nodes from the hidden set into the visible set, with no additional round-trips for already-fetched data.

---

## Amendment — v0.7.1.2 (Presentation Nodes)

**Status: Accepted**

The Graph Explorer may create **presentation-only nodes** that exist exclusively in React Flow state. These are never stored in Neo4j or PostgreSQL. They are deterministically generated from graph DTOs at render time and carry IDs prefixed with `pnode:` to distinguish them from real asset UUIDs.

### Permitted presentation nodes

| Type | ID prefix | Description |
|---|---|---|
| `RegionGroup` | `pnode:region:{region}` | Aggregates all Subnets in a GCP region into a single dashed-border node. Double-click expands to actual Subnet nodes. |
| `FirewallGroup` | `pnode:fwgroup:{vpc_id}` | Future: aggregates Firewall Rules by VPC. Not yet implemented. |

### How RegionGroup works

Instead of rendering 101 Subnet nodes (each a separate rectangle), the budget filter groups them by `region` property and produces N `RegionGroup` nodes — typically 3–8 for a real GCP project. The label shows `{region} ({count} subnets)`.

- **Expansion**: double-clicking a `RegionGroup` node inserts the real Subnet nodes from `allNodesRef` (no API call). The `RegionGroup` node is removed.
- **Collapse**: the `RegionGroup` node is re-inserted and the Subnet nodes are removed. The collapsing uses `regionGroupsRef` to retrieve the stored original `RegionGroup` node, and `budgetStateRef` to restore the original edges connected to that group node.
- **Idempotent**: re-expanding an already-expanded region group is a no-op.

### Constraints

- Presentation nodes must never be persisted to the backend, serialised to URLs, or sent to any graph API endpoint.
- Expansion of a `RegionGroup` node consults only `allNodesRef` (client-side cache) — not a new API call.
- Collapse removes only the nodes introduced by that specific expansion that have no connections outside the introduced set.
- The `pnode:` ID prefix means a UUID uniqueness collision with a real Neo4j node is impossible.

### Why

Enterprise GCP projects routinely have 50–200 subnets across 3–8 regions. Rendering all subnets initially produces an unreadable "barcode" of identical rectangles. Region grouping reduces visual noise from O(subnets) to O(regions) without losing any data — the subnets are one double-click away. This is a pure UI architecture decision with zero backend overhead.

### Decision table update

| Node type | Initial visibility |
|---|---|
| Project | Always (1 node, pill shape) |
| VPCNetwork | All (hexagon shape) |
| **RegionGroup (presentation)** | **One per GCP region — replaces individual Subnet nodes** |
| Subnet | Hidden under RegionGroup; expanded on double-click |
| LoadBalancer | All |
| GKECluster | All |
| ComputeInstance | Only those connected to a visible Subnet |
| FirewallRule | Hidden |
| ServiceAccount | Hidden |
| StaticIPAddress | Hidden |
| StorageBucket | Hidden |
| CloudSQLInstance | Hidden |

---

## Amendment B — v0.7.1.3 (Presentation Clusters + Radial Topology Layout)

**Status: Accepted**

### Motivation

The v0.7.1.2 `RegionGroup` node used the existing `infra-node` card shape with a dashed border. This was visually unclear: it looked like a small resource node rather than a container aggregating potentially dozens of subnets and hundreds of VMs. Additionally, the Dagre hierarchical layout produced a horizontal barcode of identically-sized rectangles — visually uninformative because all nodes were at the same weight.

Two changes address this:

1. **Presentation Clusters:** `RegionGroup` nodes are re-styled as cluster cards — a wider dashed-border container that shows counts of the resources *inside* (VMs, LBs, GKE clusters, subnets). This makes the cluster visually readable without expanding it.

2. **Radial Topology Layout:** The Dagre dependency is removed entirely. Layout is now a custom `applyRadialLayout` function with four tiers:
   - **Row 0:** Project node (top center, dominant pill shape)
   - **Row 1:** VPC nodes (horizontal row, hexagon shape, spread by region count)
   - **Row 2:** RegionGroup cluster cards (fanned horizontally below each VPC; LB/GKE placed to the right)
   - **Row 3+:** Compute nodes and remaining resources (only visible in Expanded mode)

### RegionGroup cluster card: what counts are shown

The `buildRegionGroups(subnetFlowNodes, allFlowNodes)` function now receives the full cached node list and counts resource types per region client-side. The counts are derived from `allFlowNodes` (the complete in-memory project graph, not just the budget nodes) so a cluster card correctly shows `8 VM · 2 LB · 42 subnets` even when those VMs are not in the current render.

| Badge | Condition |
|---|---|
| `N VM` | count of `ComputeInstance` nodes in this region in `allFlowNodes` |
| `N LB` | count of `LoadBalancer` nodes in this region in `allFlowNodes` |
| `N GKE` | count of `GKECluster` nodes in this region in `allFlowNodes` |
| `N subnets` | always shown; count of `Subnet` nodes grouped into this cluster |

Zero-count badges are suppressed (a region with no VMs shows no `0 VM` badge).

### Layout algorithm constraints

- `applyRadialLayout` is a pure function: `(nodes, edges) → nodes with updated positions`.
- It has no external dependencies (the Dagre library is removed).
- VPC horizontal spacing is adaptive: wider gaps when more RegionGroups exist per VPC.
- RegionGroup fan spacing is bounded to prevent overlaps at low counts and excessive spread at high counts.
- The function works correctly in both Topology mode (budget nodes) and Expanded mode (all nodes).

### Canonical UI label changes (v0.7.1.3)

| Resource type | Old label | New label |
|---|---|---|
| `ServiceAccount` | Svc Acct | SA |
| `StorageBucket` | Storage | Bucket |
| `StaticIPAddress` | Static IP | IP |
| `FirewallRule` | Firewall | FW |
| `LoadBalancer` | Load Bal. | LB |
| `CloudSQLInstance` | Cloud SQL | SQL |

---

## Amendment C — v0.7.1.4.1 (Active Region Clusters Only + Center-Out Ordering)

**Status: Accepted**

### Active region rule

Region Cluster presentation nodes are generated **only for regions that contain at least one discovered asset**. Regions with zero assets are never rendered.

**Asset types that activate a region:**

| Type | Notes |
|---|---|
| `ComputeInstance` | |
| `GKECluster` | |
| `CloudSQLInstance` | |
| `LoadBalancer` | |
| `Subnet` | |
| `StaticIPAddress` | Regional addresses only |

Assets whose `region` property is `"global"` or absent do not activate any region cluster. They remain attached directly to the Project or VPC node.

**Implementation:** `buildRegionGroups` builds the active region set as the union of: regions that have at least one Subnet child AND regions that appear in `allFlowNodes` with an activating type. `ACTIVE_REGION_TYPES` is the canonical set governing this logic.

### Center-out ordering rule

Within each VPC's semicircle, Region Clusters are positioned so that the busiest region (highest total asset count: subnets + VMs + LBs + GKE) occupies the **center angle** (≈ 270° — straight down). Less-populous regions fan outward symmetrically:

```
rank 0 (busiest)   → center slot
rank 1             → first slot left of center
rank 2             → first slot right of center
rank 3             → second slot left
rank 4             → second slot right
…
```

This makes the dominant region immediately visually prominent. Users scanning the topology for their primary infrastructure naturally look center-first.

**Weight formula:** `weight = subnet_count + vm_count + lb_count + gke_count`

**Why this matters:** In projects with mixed-density regions (e.g. `us-central1` with 32 assets vs `europe-west1` with 2 assets), the alphabetical ordering would place them arbitrarily. Center-out ordering makes the graph read as an architecture diagram: most important infrastructure at center, secondary at edges.
