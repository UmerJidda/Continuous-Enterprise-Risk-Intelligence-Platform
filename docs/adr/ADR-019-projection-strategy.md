# ADR-019: Projection Strategy

## Status
Proposed

## Context

After each successful GCP discovery run, CERIP must write the discovered assets into Neo4j as graph nodes and relationships. The question is how: full rebuild or incremental update?

Full rebuild means: after every discovery run, delete all Neo4j nodes for that project and re-insert them from scratch. This is simple to reason about — the graph always converges to the current PostgreSQL state — but has serious operational consequences. A project with 500 assets and 1,200 relationships must execute 1,700 DELETE operations followed by 1,700 CREATE operations on every scan cycle. As the inventory grows, so does the rebuild cost. More critically, deleting all nodes before re-inserting them leaves a window where the graph is empty — any concurrent query (Phase 3 attack path detection, Phase 5 risk scoring) during that window returns false "no assets" results.

Incremental projection means: compute a diff between what PostgreSQL says is active and what Neo4j currently holds, then execute only the changes: INSERT new nodes, UPDATE changed properties, DELETE stale nodes, MERGE relationships. This is more complex to implement but produces a live graph that is never empty and whose update cost is proportional to the change set, not the total asset count.

The choice has downstream implications for Phase 3 (attack path engine runs against a live graph), Phase 4 (finding instances are attached to existing nodes), and Phase 5 (risk scores depend on stable node identity across runs).

## Options Considered

1. **Full rebuild on every discovery run** — pros: always consistent, simple code, no stale detection logic; cons: empty-graph window during rebuild, O(n) cost on every run regardless of change volume, destroys Phase 3 finding instances attached to nodes (they would need to be re-created or orphaned), unstable node identity across runs if Neo4j internal IDs are used.

2. **Incremental projection on every discovery run (chosen)** — pros: graph is always populated (never empty), update cost proportional to change set, node identity is stable (MERGE on `asset_uuid`), Phase 3 finding instances survive projection runs; cons: requires stale detection logic to remove deleted assets, more complex to implement and test.

3. **Manual-only projection (no automatic trigger)** — pros: operator control; cons: graph is perpetually behind the discovery data; useless for real-time risk analysis.

## Decision

**Projection is incremental.** The graph is never fully rebuilt. Every projection run executes only the operations required to converge the graph toward current PostgreSQL state: INSERT new nodes, UPDATE changed properties on existing nodes, DELETE stale nodes, MERGE (upsert) relationships.

**Projection is triggered automatically after every successful discovery run.** In `_run_job` (the background discovery thread), after `db.commit()` and before the thread exits, the Graph Projection Engine is invoked. If Neo4j is not configured (`NEO4J_URI` not set), this step is silently skipped. If projection fails for any reason, the failure is logged and appended to the job log but does not change the discovery run's `status` — a projection failure does not retroactively fail a successful discovery run.

**Projection is scoped to the completed run's `account_id` (GCP project).** Only assets for that project are read from PostgreSQL and projected. Other projects' nodes are not touched. This keeps each projection bounded and avoids cross-project interference.

**Stale node detection is mandatory.** After projecting the current active assets, the engine queries Neo4j for all node `asset_uuid` values for the given `project_id`. Any UUID present in Neo4j but absent from the current active PostgreSQL set is stale (the asset was deleted or moved) and is deleted with `DETACH DELETE`.

**MERGE semantics for idempotency.** All node and relationship writes use Cypher `MERGE` — they are safe to re-run. A projection run that is interrupted mid-way can be re-run without producing duplicate nodes.

**A manual projection endpoint exists at `POST /api/v1/graph/project`.** This endpoint accepts an optional `account_id` parameter. If provided, it projects that account. If omitted, it discovers all unique account IDs from active PostgreSQL assets and projects each one. This endpoint is the recovery path when automatic post-discovery projection fails.

**Relationship drift is handled during projection.** When an asset changes its subnet, service account, or static IP between scans, the new projection run creates the new relationship (via MERGE) and the stale relationship is left in place. Explicit relationship deletion is scoped to deleted nodes (DETACH DELETE removes all connected relationships automatically). Full relationship reconciliation per asset is a Phase 3 enhancement.

## Consequences

### This enables:
- Phase 3 attack path detection can query a continuously-populated graph; it never sees an empty window
- Projection cost scales with scan change volume, not total asset count — suitable for inventories of thousands of assets
- A failed projection run can be re-run via the manual endpoint without risk of duplication
- Node identity is stable across runs (MERGE on `asset_uuid`), so Phase 4 finding instances can safely hold references to node UUIDs

### This makes harder:
- Stale relationship cleanup requires explicit logic or a separate reconciliation pass; in v0.7.0, stale relationships on surviving nodes are not deleted (they are orphaned until the node they point to is deleted)
- The projection engine must be invoked from the discovery job thread, which adds an import dependency from `discovery_job.py` into the `graph` package. This dependency is guarded by a runtime `is_neo4j_configured()` check so it does not affect tests or deployments without Neo4j.

### This explicitly forecloses:
- **Full graph rebuild on each run.** No code path should delete all nodes for a project and recreate them. The DETACH DELETE operation is scoped to individual stale nodes, never to all nodes for a project.
- **Manual-only projection.** Every successful discovery run triggers automatic projection if Neo4j is configured.

## Skill Developed

Incremental graph synchronisation design: the ability to model a projection pipeline as a diff-apply loop (detect new, update existing, delete stale) rather than a rebuild loop, and to reason about the idempotency and convergence guarantees that `MERGE` semantics provide.

## Interview Angle

"Why not just delete all Neo4j nodes for a project and re-insert them after each scan? Isn't that simpler?"

The answer: it is simpler to implement but introduces an empty-graph window during which concurrent queries return false results. It also destroys finding instances (AttackPath, RiskFinding) that Phase 3 attaches to specific nodes — a full rebuild would require those instances to be re-created or orphaned on every scan cycle. MERGE-based incremental projection keeps the graph continuously populated, is idempotent, and scales with change volume rather than total asset count.
