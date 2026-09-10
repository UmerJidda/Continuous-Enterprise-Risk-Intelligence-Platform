# ADR-020: Graph Identity

## Status
Proposed

## Context

Every Neo4j node needs a stable, unique identifier. Several options are available: Neo4j's internal element ID (auto-assigned by Neo4j), a new UUID generated at projection time, or the existing `asset_id` already in PostgreSQL.

The choice has direct consequences for:
- **Traceability**: can a graph node be linked back to its PostgreSQL record?
- **Idempotency**: can MERGE operations match the right node on re-run without creating duplicates?
- **Stability**: if a node is deleted and re-created (e.g., after a rebuild), does it get the same identity?
- **Phase 3 compatibility**: can attack path findings reference nodes by a stable key that survives projection runs?

## Options Considered

1. **Neo4j internal element ID** — assigned by Neo4j, not controllable from application code. Changes if the node is deleted and re-created. Not portable across Neo4j instances. Cannot be used in MERGE matching. Exposing internal IDs outside Neo4j couples external systems to Neo4j's internal storage layout — a known anti-pattern in Neo4j documentation. Rejected.

2. **New UUID generated at projection time** — random UUID4 assigned each time a node is projected. Not stable across projection runs: if a node's UUID changes on every run, Phase 3 findings attached to the old UUID become orphaned. Does not allow MERGE-by-identity. Rejected.

3. **Existing PostgreSQL `asset_id` (SHA-256 hash from `generate_asset_id`) (chosen)** — deterministic, derived from `(provider, asset_type, native_id)` tuple. Stable across re-scans, projection runs, and Neo4j instance restarts. Allows MERGE by identity: `MERGE (n:Asset {asset_uuid: $asset_uuid})`. Provides a join key back to PostgreSQL. Phase 3 findings that reference a node UUID survive projection runs as long as the underlying asset exists in PostgreSQL.

## Decision

**Every Neo4j node uses the PostgreSQL `asset_id` as its `asset_uuid` property.** The `asset_id` is the SHA-256 deterministic hash produced by `cerip.validation.identity.generate_asset_id(provider, asset_type, native_id)`. It is the primary key of the `assets` table in PostgreSQL and the MERGE key for all graph nodes.

The property is named `asset_uuid` on Neo4j nodes to match the ADR vocabulary (ADRs 017, 018, 019 use "asset_uuid" throughout). In Python code, this value is accessed as `asset.asset_id` from the `Asset` domain model and stored as `asset_uuid` in the `GraphNode` dataclass and on the Neo4j node.

**Neo4j internal element IDs are never exposed outside Neo4j.** No API response, log message, or application model may reference a Neo4j internal element ID. The only stable external identifier for a graph node is `asset_uuid`.

**A unique constraint on `asset_uuid` is created at startup.** `Neo4jGraphRepository.setup_constraints_and_indexes()` creates `CREATE CONSTRAINT asset_uuid_unique IF NOT EXISTS FOR (n:Asset) REQUIRE n.asset_uuid IS UNIQUE`. This constraint:
- Prevents duplicate nodes from forming if a MERGE race occurs
- Makes `asset_uuid`-based lookups use the index instead of a full scan
- Is idempotent (`IF NOT EXISTS`) — safe to re-run on every startup

**Project nodes use a synthetic identity.** GCP projects do not have a corresponding row in PostgreSQL's `assets` table. The Graph Projection Engine synthesises `(:Project)` nodes with `asset_uuid = "project:gcp:{project_id}"`. This identity is:
- Deterministic (same project ID always produces the same UUID)
- Stable across projection runs
- Distinguishable from real asset UUIDs (real UUIDs are 64-character SHA-256 hex strings; synthetic project UUIDs start with `"project:gcp:"`)

Phase 3 code that resolves `asset_uuid` to a PostgreSQL row must handle the case where the lookup returns nothing (indicating a synthetic project node rather than a discovered asset).

**Relationship identity is derived from (source_uuid, rel_type, target_uuid).** Neo4j MERGE for relationships uses `MERGE (src)-[r:REL_TYPE]->(tgt)` where src and tgt are matched by `asset_uuid`. This ensures that re-running projection does not create duplicate relationships.

## Consequences

### This enables:
- MERGE-based idempotent projection: the same asset projected twice produces exactly one node
- Phase 3 attack path findings can reference `asset_uuid` values that are stable across projection runs
- Cross-store traceability: `asset_uuid` on a Neo4j node → `assets.asset_id` in PostgreSQL → full raw payload
- Graph rebuild from scratch produces the same node identities (since SHA-256 is deterministic)

### This makes harder:
- `asset_uuid` is a 64-character hex string — not human-readable in Cypher output. Cypher queries that return nodes should also return `display_name` for readability.
- Synthetic project node UUIDs (`"project:gcp:..."`) are not resolvable via `assets.asset_id` in PostgreSQL. Any code that performs `SELECT * FROM assets WHERE asset_id = $uuid` must handle a null result for project nodes.

### This explicitly forecloses:
- **Using Neo4j internal element IDs outside Neo4j.** No application code may expose or store Neo4j element IDs.
- **Assigning new random UUIDs at projection time.** All `asset_uuid` values are deterministic.
- **Omitting `asset_uuid` from any node.** The unique constraint enforces this; projection code must always supply `asset_uuid`.

## Skill Developed

Graph identity design: the ability to reason about the difference between internal storage identifiers (Neo4j element IDs, PostgreSQL ctid), application-layer natural keys (SHA-256 asset hashes), and synthetic keys (project nodes), and to choose an identity strategy that provides stability, idempotency, and cross-store traceability simultaneously.

## Interview Angle

"What is the `asset_uuid` on your Neo4j nodes and where does it come from?"

The answer: it is the PostgreSQL `asset_id` — a deterministic SHA-256 hash of `(provider, asset_type, native_id)` produced by `generate_asset_id()`. It is stable across re-scans and projection runs. It is the MERGE key for all graph UPSERT operations and the join key from a Neo4j finding back to its PostgreSQL raw payload. Neo4j's own internal element IDs are never exposed; `asset_uuid` is the only stable external handle for a graph node.
