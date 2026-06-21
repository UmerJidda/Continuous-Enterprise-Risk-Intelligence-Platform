# ADR-009: Data Authority and Sync Model

## Status
Proposed

## Context

CERIP uses two persistent stores: PostgreSQL (raw discovery payloads and audit history) and Neo4j (security knowledge graph — relationships and all analytical findings). Asset entities such as EC2 instances, S3 buckets, and IAM roles exist as records in both stores simultaneously: their full API-response payload lives in PostgreSQL, and a projected subset of their properties lives as a node in Neo4j.

This is a dual-write situation. Without an explicit rule about which store is authoritative for what, two failure modes emerge:

1. **Silent divergence:** A sync partially fails — PostgreSQL has the new `public_ip: false` value (because the Elastic IP was removed), but Neo4j still has `public_ip: true` on the EC2 node. The Attack Path Engine reads Neo4j, finds the node still appears internet-exposed, and continues to report a Critical AP-06 finding for an asset that is no longer exposed. No error is raised; the divergence is invisible.

2. **Ambiguous authority during investigation:** A security engineer sees a discrepancy between what the UI shows (sourced from Neo4j) and what the raw scan log shows (sourced from PostgreSQL). Without an authority rule, there is no principled answer to "which one is correct?"

The v1 architecture documented in ADR-001 stated that "PostgreSQL stores what Neo4j references by ID; Neo4j stores what PostgreSQL cannot traverse" — but it did not precisely specify what happens when the two stores have different values for the same property, what the sync cadence is, or whether Neo4j node properties are independently authoritative.

This ADR establishes the explicit authority rules that ADR-001 implied but did not state.

**Connection to the template/instance schema split:** The same review cycle that produced this ADR also identified a schema-merge error: `AttackPath` had been carrying a `pattern_id` string property that referenced the `AttackPattern` template — a property-encoded relationship. The correction (replacing `pattern_id` with an explicit `INSTANCE_OF` relationship, and splitting merged nodes into template/instance pairs) is documented in the graph schema (graph-schema.md) and acknowledged as a mistake in `journal/phase-0/mistake/`. That correction does not change the data authority rules below, but it reinforces the same principle: implicit references between data stores (or between conceptually distinct entities) need explicit modeling.

## Options Considered

1. **Neo4j as primary authority for all asset properties** — pros: single source of truth for the analytical layer; cons: Neo4j asset properties are a derived subset of what the AWS/GCP API returns — treating them as authoritative means the "authoritative" record has fewer fields than the raw source, which is backwards. If a Neo4j property is manually edited (e.g., someone changes `public_ip` to correct a perceived error), that edit would be silently overwritten on the next sync — or, worse, the sync would be disabled to avoid overwriting "authoritative" manual edits, breaking the discovery pipeline.

2. **PostgreSQL as primary authority for all asset data, Neo4j purely derived** — pros: clear, unambiguous; raw API response is the most complete and trustworthy record of what AWS/GCP reported; cons: this is the correct model for asset properties, but it cannot be extended to analytical findings (ThreatScenario, AttackPath, RiskFinding) — those have no PostgreSQL equivalent, they exist only in the graph.

3. **Split authority by data type (chosen):** Different data types have genuinely different authority sources, and the authority model should reflect that explicitly rather than forcing one store to be primary for all data.

## Decision

Authority is assigned by data type, not by store:

**PostgreSQL is authoritative for raw discovery payloads.** The full, unmodified API response from each cloud discovery scan is written to PostgreSQL append-only, forming the complete audit history. If you need to know exactly what AWS's `describe_instances` returned at 14:32 UTC on a given date, that record is in PostgreSQL and PostgreSQL alone. This data is never modified after write; it accumulates.

**Neo4j is authoritative for relationships and all analytical findings.** `ThreatLibraryEntry`, `AttackPattern`, `ThreatScenario`, `AttackPath`, and `RiskFinding` nodes exist only in Neo4j. They have no PostgreSQL equivalent. Neo4j is the sole source of truth for these concepts, and querying them requires Cypher traversal — there is no SQL table to fall back to.

**Neo4j asset node properties are a derived projection, not independently authoritative.** When the Discovery Engine writes an EC2 node to Neo4j, the properties on that node (`public_ip`, `vpc_id`, `iam_profile_arn`, etc.) are a subset extracted from the latest PostgreSQL discovery record. They are correct at the time of sync and will be refreshed from PostgreSQL on every subsequent sync cycle. They are not manually editable in Neo4j — any manual edit will be overwritten on the next sync. If a property value appears wrong on a Neo4j node, the correct investigation path is: check the most recent PostgreSQL record (via `source_record_id`) to see what the discovery scan actually returned, not to edit Neo4j directly.

**Every Neo4j asset node carries `source_record_id`** pointing to its canonical PostgreSQL row. This property is set on CREATE and updated on every sync to point to the most recent scan record. Any finding (ThreatScenario, AttackPath, RiskFinding) that references an asset node is therefore traceable back to the exact raw API response that produced the asset's current property values.

**Divergence resolution: PostgreSQL wins, resolved by re-sync.** If PostgreSQL and Neo4j asset properties diverge (e.g., a sync worker died partway through, leaving some nodes updated and others stale), the resolution mechanism is a re-sync of the affected nodes driven from the PostgreSQL record — never a manual Neo4j edit. The re-sync is idempotent (uses MERGE semantics as described in ADR-006) and can be re-run safely any number of times.

**Sync cadence:** Asset node properties in Neo4j are considered stale after one full scan cycle without a sync confirmation. The Discovery Engine writes a sync completion record to PostgreSQL after each successful cycle; the Attack Path Engine checks this record before running and refuses to process a graph that has not been synced within the configured staleness window (default: 2 × the scan interval). This prevents the Attack Path Engine from computing paths on stale data without raising an error.

## Consequences

### This enables:
- Unambiguous audit trail: every RiskFinding can be traced back to the exact raw API response that produced the asset properties it was scored against, via `source_record_id` → PostgreSQL row
- Clear debugging path when findings look wrong: check PostgreSQL first (what did the scan see?), then Neo4j (is the projection current?), then the analysis engine (did it read the right properties?)
- Safe re-sync: PostgreSQL's append-only discovery records allow the graph to be fully rebuilt from scratch at any time without loss of raw data
- Attack Path Engine integrity: the staleness guard prevents silent false results from a partially-synced graph

### This makes harder:
- Operational complexity: the sync pipeline must be monitored; a failed sync that isn't detected produces stale graph data that looks current
- The sync completion record in PostgreSQL becomes a critical control point — if it is written before sync is actually complete (e.g., due to a crash after partial write), the staleness guard provides false confidence. The sync record must be written as the last step of a successful cycle, not the first.

### This explicitly forecloses (for now):
- **Manual Neo4j asset property edits:** Not permitted. Any manual edit is overwritten on next sync. If a property value is wrong, the fix is to correct the discovery logic, not the graph.
- **PostgreSQL as an analytical query target:** Analytical queries (attack paths, risk scores, threat scenarios) run against Neo4j exclusively. PostgreSQL is not queried by the Attack Path Engine or Risk Correlation Engine.
- **Neo4j as an audit log:** The audit history of raw discovery data lives in PostgreSQL only. Neo4j retains only the current-state projection plus historical finding nodes; it is not a substitute for PostgreSQL's append-only record.

## Skill Developed

Distributed data authority design: the ability to reason precisely about which store owns which data, what happens when stores diverge, and how to design sync pipelines that are deterministic, auditable, and safe to re-run — a common and underappreciated challenge in systems that combine relational and graph stores.

## Interview Angle

"How do you handle the dual-write problem between your relational store and your graph store — if both PostgreSQL and Neo4j have properties for the same EC2 instance and they disagree, which one wins and why?"
