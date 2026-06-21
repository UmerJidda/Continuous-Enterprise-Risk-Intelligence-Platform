# ADR-001: Graph-First Architecture

## Status
Proposed

## Context

CERIP's core analytical problem is this: given a set of cloud resources, IAM identities, pipelines, and data stores, determine which multi-hop chains from internet-accessible entry points to sensitive data are exploitable by an attacker. This is fundamentally a *traversal* problem — the question is not "what properties does this resource have?" but "what can an attacker reach from here, and through what sequence of relationships?"

The driving example: an attacker starts with write access to a GitHub repository. That repository runs a GitHub Actions pipeline. The pipeline deploys to an EC2 instance. That EC2 instance has an instance profile role attached. The role has `s3:GetObject` permissions on a bucket. The bucket contains credentials tagged as sensitive data. The full chain is:

```
User -[CAN_ACCESS]-> GitHubRepo -[DEPLOYS_TO]-> Pipeline -[DEPLOYS_TO]-> EC2 -[CAN_ASSUME]-> Role -[CAN_ACCESS]-> S3Bucket -[STORES]-> SensitiveData
```

This is a 6-hop chain across 7 entity types. To answer "is this path exploitable?" in a relational database, you would need at minimum 6 JOINs — and that's for this specific pattern. To answer "what are *all* paths from any internet-exposed asset to any SensitiveData node within N hops?" you would need recursive CTEs, self-joins, or application-side BFS/DFS logic. For a fixed pattern library of 10 attack paths (the locked scope), each requiring a different 3–6 hop traversal, this relational approach produces 10 complex, hard-to-maintain queries that must be updated every time a new asset type or relationship type is added.

The decision point: should CERIP store security data in a relational database and compute traversals at query time using SQL recursive CTEs, or should it use a purpose-built graph database where traversal is a first-class operation?

Forces at play:
- Query complexity: multi-hop variable-length path queries are core to the product, not edge cases
- Schema evolution: new asset types (GCE, CloudStorage) and new relationship types (CAN_PASS_ROLE, CAN_ACTION) will be added; relational schemas require migrations for new entity types
- Developer experience: security engineers reasoning about attack paths think in graphs, not in JOIN trees
- Performance: graph databases store adjacency lists natively; SQL databases must compute them at query time
- Learning value: the graph-first approach forces deep understanding of graph data modeling, which is directly interview-relevant for security architecture roles

## Options Considered

1. **Pure PostgreSQL with recursive CTEs** — pros: single data store, no additional infrastructure, team familiarity with SQL; cons: recursive CTEs for variable-length paths (e.g., `MATCH path of length 1..6`) are verbose, slow on large graphs, and require application-side logic to handle relationship-type filtering; every new relationship type requires schema changes; the 6-hop traversal above would require a ~100-line CTE; no native graph visualization support

2. **Amazon Neptune** — pros: managed graph database (no ops overhead), supports both Gremlin and SPARQL, AWS-native; cons: no free local dev environment (minimum cost ~$0.10/hr), significantly higher friction for development iteration, requires VPC/networking for local testing, no compelling reason to choose it over Neo4j for this use case — BloodHound (the canonical security graph tool) uses Neo4j, establishing it as the community standard for security graph analysis

3. **Plain in-memory graph (NetworkX or igraph)** — pros: zero infrastructure, pure Python, fast for small graphs; cons: no persistence (graph is rebuilt from scratch on every analysis run), no query language (traversal logic is Python code, not declarative Cypher), no built-in visualization or tooling, doesn't scale past ~100k nodes without memory constraints, and developing NetworkX skills is not interview-relevant for the security architecture profile

4. **Neo4j (chosen)** — pros: Cypher is purpose-built for variable-length path queries and is the most expressive graph query language available; strong security tooling precedent (BloodHound, Cartography both use Neo4j); free Community Edition runs locally via Docker; extensive attack-path/graph-traversal documentation and community support; Cypher's `MATCH (a)-[*1..6]->(b)` syntax directly expresses the core analytical queries; cons: additional infrastructure component, team must learn Cypher, schema changes still require care

## Decision

Use Neo4j as the primary analytical data store, with PostgreSQL as the system of record for raw discovery data and audit history. The two stores are complementary, not redundant: PostgreSQL stores what Neo4j references by ID; Neo4j stores what PostgreSQL cannot traverse.

## Consequences

### This enables:
- Variable-length path queries in Cypher with concise, readable syntax (e.g., `MATCH p = (entry:EC2 {public_ip: true})-[*1..5]->(data:SensitiveData) RETURN p`)
- Addition of new asset node types (GCE, Lambda, CloudStorage) without schema migrations — just create nodes with new labels
- Native graph visualization tooling (Neo4j Browser, Bloom) for development and debugging
- Direct conceptual alignment with BloodHound's attack-path methodology — CERIP can be explained in the same vocabulary
- Pattern-based attack path detection (AP-01 through AP-10) expressed as Cypher queries rather than multi-JOIN SQL

### This makes harder:
- Local development setup requires Docker + Neo4j container (vs. SQLite for pure-SQL approach)
- Cypher is a new query language to learn — initial investment, though it pays back quickly for traversal-heavy queries
- Transactions spanning both PostgreSQL and Neo4j require careful coordination (two-phase commit is not supported; use eventual consistency with idempotent writers)
- Reporting and analytics queries that aggregate across many findings are more natural in SQL; these live in PostgreSQL, not Neo4j

### This explicitly forecloses (for now):
- **Temporal/historical graph state:** v1 stores the current state of the graph; historical snapshots (e.g., "what did the attack surface look like 30 days ago?") are not supported. The `discovered_at` / `last_seen_at` / `deleted_at` properties support basic lifecycle tracking, but full historical graph state (e.g., bitemporal graphs) is out of scope. This is an acknowledged limitation.
- **Graph ML / GNN-based analysis:** Graph Neural Networks for anomaly detection or path prediction are not in scope. The current schema is not designed for ML feature extraction.
- **Multi-cloud cross-account graph federation:** v1 models each account/project as an `AWSAccount` or `GCPProject` node. True federation across organizations with different identity providers is not supported.

## Skill Developed

Graph data modeling for security: the ability to translate real-world attack paths into precise node/relationship schemas, reason about traversal complexity, and explain why graph databases outperform relational databases for connected security data problems.

## Interview Angle

"Walk me through a complex architectural decision you made — specifically, why did you choose a graph database over a relational database for this security platform, and what would the alternative have looked like?"

---

## Phase 0 Review Corrections (cross-reference)

Two corrections were identified during Phase 0 review and applied as amendments after the initial Phase 0 deliverables were written:

**1. Template/instance schema split (see graph-schema.md):** The original schema merged static template data (the pattern definition for AP-06) with dynamic instance data (a specific detected occurrence of AP-06 against a specific EC2 instance) into a single `AttackPath` node carrying a `pattern_id` string property. This was corrected by introducing separate `AttackPattern` (template) and `AttackPath` (instance) node types, connected by an `INSTANCE_OF` relationship. The same split was applied to `ThreatScenario` → `ThreatLibraryEntry` + `ThreatScenario`. The original `pattern_id` property was a property-encoded relationship — a signal that an explicit edge was needed instead.

**2. Data authority model (see ADR-009):** The original architecture description stated that "PostgreSQL stores what Neo4j references by ID" without specifying what happens when the two stores diverge, whether Neo4j asset properties are independently authoritative, or how sync failures are detected and resolved. ADR-009 establishes the explicit authority rules: PostgreSQL is authoritative for raw discovery payloads; Neo4j is authoritative for relationships and analytical findings; Neo4j asset properties are a derived projection refreshed from PostgreSQL on every sync cycle; if divergence occurs, PostgreSQL wins and resolution is a re-sync, never a manual Neo4j edit.

Both corrections were caught before any code was written. The journal entry `journal/phase-0/mistake/2025-XX-XX-schema-merge-and-authority-model.md` documents the reasoning behind how these errors occurred and what they reveal about graph data modeling discipline.
