# CERIP — Claude Code Context

## What this project is

CERIP (Continuous Enterprise Risk Intelligence Platform) is a personal skill-development project. It is not a commercial product. The "customer" is the person building it — specifically for demonstrating Security Architecture, Cloud Security, and DevSecOps competency in interviews 12–18 months from now.

The authoritative product definition is in `docs/architecture/product-vision.md`. Read it before making any architectural suggestion.

## Current phase

**Phase 0 — Complete.** All deliverables are Markdown documents. No production code exists yet.

**Phase 0.5 is next:** Terraform lab environment in AWS (EC2, S3, Lambda, IAM users/roles, GitHub Actions workflow with intentional vulnerabilities matching AP-01 through AP-10). No application code until the lab exists to validate against.

**Phase 1** begins FastAPI scaffolding and Neo4j connection after Phase 0.5 lab is live.

## Locked decisions — do not redesign without an ADR amendment

These are settled. If a task would change them, write an ADR amendment first and flag it explicitly.

| Decision | Where documented |
|----------|-----------------|
| Graph-first architecture (Neo4j for all traversal, relationships, findings) | ADR-001 |
| Risk formula: `Likelihood × Impact × Reachability` (max 25) | ADR-002 |
| Neo4j over Neptune / in-memory graph | ADR-003 |
| STRIDE + ATT&CK for threat modeling | ADR-004 |
| Pattern-based attack path detection, locked at 10 patterns (AP-01..AP-10) | ADR-005 |
| Soft delete for asset nodes (`deleted_at` property, never hard delete) | ADR-006 |
| Confirmed AttackPath instances outrank unconfirmed ThreatScenarios in risk correlation | ADR-007 |
| AI Advisor: RAG-only, no agents, no fine-tuning, no autonomous remediation | ADR-008 |
| PostgreSQL authoritative for raw payloads; Neo4j authoritative for relationships + findings; Neo4j asset properties are derived projections | ADR-009 |

## Schema — key concepts

The graph schema is in `docs/architecture/graph-schema.md`. Critical points:

- **Template nodes** (small, stable cardinality): `AttackPattern` (10 static entries, AP-01..AP-10) and `ThreatLibraryEntry`. These are written once and do not grow with scans.
- **Instance nodes** (large, growing): `AttackPath`, `ThreatScenario`, `RiskFinding`. Created per scan when a pattern matches real assets. Connected to templates via `INSTANCE_OF`.
- `pattern_id` belongs on `AttackPattern` (template), not on `AttackPath` (instance). To query AP-06 instances: `MATCH (ap:AttackPath)-[:INSTANCE_OF]->(pat:AttackPattern {pattern_id: "AP-06"})`.
- `RiskFinding.status` has five states: `OPEN`, `ACCEPTED`, `MITIGATED`, `FALSE_POSITIVE`, `EXPIRED`. If MITIGATED but the underlying path is still `active: true`, set `status_conflict: true` — do not auto-revert.
- PostgreSQL `source_record_id` on every Neo4j asset node links back to the raw discovery record.

## Phase 0 scope rule (still enforced until Phase 1 begins)

No production code under `backend/`, `frontend/`, or `terraform/` — only `.gitkeep` files. Cypher sketches inside Markdown documents are permitted. If you find yourself writing a `.py`, `.ts`, or `.tf` file, stop and flag it.

## Journal

`journal/phase-0/` holds first-person reasoning entries. Each entry uses the template in its folder. These are not task logs — they record what was understood, what changed, and what surprised. Write in the voice of the person who made the decision, not as a summary.

## Interview bar

Every document in this repo should be written so the author can explain it from memory in an interview 12 months from now. Prefer precision and concrete examples over generic descriptions. "Graph databases are good for connected data" is not a useful sentence here. "The AP-06 detection query is 7 lines of Cypher; the equivalent PostgreSQL recursive CTE was 80 lines" is.
