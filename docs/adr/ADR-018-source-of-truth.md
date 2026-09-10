# ADR-018: Source of Truth

## Status
Proposed

## Context

CERIP now writes asset data to two persistent stores: PostgreSQL (the existing inventory layer) and Neo4j (the Phase 2 graph layer introduced in v0.7.0). Every discovered GCP resource will have a row in PostgreSQL's `assets` table **and** a node in Neo4j's graph. This creates a dual-write situation.

Without a precise authority rule, two failure modes emerge:

1. **Silent divergence on property updates.** A new discovery run finds that a Compute Engine instance no longer has a public IP. PostgreSQL is updated immediately (the `upsert` in `InventoryService.process_asset` runs atomically). The Neo4j projection worker runs later — or fails partway through. Now PostgreSQL says `public_ip: false` and Neo4j still says `public_ip: true`. Phase 3's attack path engine reads Neo4j and continues to flag the instance as internet-exposed. No error is surfaced.

2. **Ambiguous write target for raw payloads.** If Neo4j nodes stored the full API response JSON (the `metadata_json` column equivalent), a developer debugging a false finding could not know which store had the ground truth for what GCP actually returned at scan time.

ADR-009 established the general principle — "PostgreSQL is authoritative for raw payloads; Neo4j is authoritative for relationships and findings" — but did not specify how this applies when Neo4j stores asset node properties, how `source_record_id` works, or what "must not duplicate" means in practice for graph nodes. This ADR makes those rules explicit for the Phase 2 graph layer.

## Options Considered

1. **Neo4j as primary authority for all graph-visible properties** — pros: single read target for the analytical layer; cons: Neo4j properties are a derived subset of the full API response; treating them as authoritative means the "ground truth" record has fewer fields than the raw source, which is logically inverted. Manual Neo4j edits would either be overwritten on the next projection or would require disabling projection to preserve them, breaking the pipeline.

2. **Mirror full `metadata_json` into Neo4j nodes** — pros: each store is self-contained; cons: Neo4j's graph memory is consumed by JSON blobs that contribute nothing to traversal; every property update requires two writes to two stores with no transactional guarantee; the graph becomes a redundant copy of the relational store rather than a complementary model.

3. **Split authority by data class, no payload duplication (chosen)** — PostgreSQL owns what it already owns; Neo4j adds only what PostgreSQL cannot provide (traversal-relevant properties and relationships). The two stores are complementary, not mirrored.

## Decision

**PostgreSQL is authoritative for raw discovery payloads, asset history, and discovery run records.** The full, unmodified API response from each GCP scan is written to `assets.metadata_json` append-style (history rows accumulate in `asset_history`). This data is the definitive answer to "what did GCP return at this point in time?" It is never stored in Neo4j.

**Neo4j is authoritative for graph nodes, relationships, and topology traversal.** After each successful discovery run, the Graph Projection Engine reads active assets from PostgreSQL and writes lean graph nodes to Neo4j. These nodes contain only the properties needed for graph traversal and display: `asset_uuid`, `provider`, `resource_type`, `display_name`, `project_id`, `region`, `last_seen_at`. No raw payloads, no metadata blobs, no etag, no fingerprint fields.

**Every Neo4j node carries `asset_uuid` set to the PostgreSQL `asset_id` (SHA-256 hash from `generate_asset_id`).** This is the join key between the two stores. Any Phase 3 finding that references a Neo4j node is traceable back to its PostgreSQL record via `asset_uuid` → `assets.asset_id`. This property is named `asset_uuid` on Neo4j nodes to match the ADR vocabulary; it maps directly to `asset_id` in the Python domain model.

**Neo4j node properties are a derived projection, not independently authoritative.** If a Neo4j node's `display_name` looks wrong, the correct action is to check the PostgreSQL `assets` row (via `asset_uuid`) — not to edit Neo4j directly. Neo4j properties are refreshed from PostgreSQL on every projection run. A manually edited Neo4j property will be overwritten.

**Neo4j must not duplicate discovery payloads.** `metadata_json`, raw API responses, labels, etags, fingerprints, and other bulk fields from the GCP API are stored in PostgreSQL only. Neo4j nodes are intentionally lean. If a graph query needs raw payload data, it joins to PostgreSQL via `asset_uuid`.

**Project nodes are synthetic.** GCP projects are not individually discovered as asset records in PostgreSQL (there is no `AssetType.GCP_PROJECT`). The Graph Projection Engine synthesises `(:Project)` nodes from the unique `account_id` values of the assets being projected. Their `asset_uuid` is `"project:gcp:{project_id}"` — a deterministic string that is stable across projection runs but has no corresponding row in the `assets` table.

## Consequences

### This enables:
- Clear debugging path: a wrong value on a Neo4j node → check PostgreSQL via `asset_uuid` → see exactly what the discovery scan returned
- Safe re-projection: PostgreSQL's append-only discovery records allow the graph to be fully rebuilt from scratch at any time; re-projection is idempotent
- Lean graph: Neo4j nodes are small and traversal-optimised; no wasted memory on JSON blobs that only matter for audit purposes
- Phase 3 traceability: every future `AttackPath` or `RiskFinding` can cite an `asset_uuid` that resolves to both the Neo4j node (current topology) and the PostgreSQL row (raw evidence)

### This makes harder:
- Graph-only queries cannot answer "what did the GCP API return for this field?" — they must join to PostgreSQL. This is intentional; it is not a bug.
- Synthetic project nodes have no PostgreSQL backing row, which means `asset_uuid` lookups for project nodes will return nothing from PostgreSQL. Phase 3 code must handle this case.

### This explicitly forecloses:
- **Storing `metadata_json` or equivalent blobs in Neo4j nodes.** Any PR that copies raw payload fields into graph node properties violates this ADR.
- **Neo4j as an audit log.** Historical scan data lives in `asset_history` in PostgreSQL only.
- **Treating Neo4j node properties as independently editable.** All writes to Neo4j node properties go through the Graph Projection Engine, which derives values from PostgreSQL.

## Skill Developed

Dual-store data authority design: the ability to define which store is authoritative for which data class in a system that deliberately uses two complementary persistence models, and to enforce those boundaries via explicit ADR rules rather than informal convention.

## Interview Angle

"If your Neo4j node shows a Compute Engine instance as publicly accessible but your PostgreSQL record shows it isn't — which one is correct, and how do you fix it?"

The answer: PostgreSQL is authoritative for asset properties. The Neo4j projection is stale — the most recent discovery run updated PostgreSQL but the projection worker had not yet completed. Resolution: trigger a projection run. If Neo4j shows a stale value after projection, there is a bug in the projection logic — investigate the projector, not the Neo4j node.
