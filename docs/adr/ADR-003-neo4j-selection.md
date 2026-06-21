# ADR-003: Neo4j as the Graph Database

## Status
Proposed

## Context

ADR-001 established that CERIP requires a graph database. ADR-003 justifies the specific choice of Neo4j over other graph-capable options. This matters because "we need a graph database" and "we need Neo4j specifically" are separate decisions, and the second is answerable only by comparing the available options against CERIP's concrete requirements.

CERIP's core requirements for a graph store:
1. Variable-length path traversal: `MATCH (a)-[*1..6]->(b)` style queries must be fast and expressive
2. Local development simplicity: the full stack must run on a developer laptop without cloud accounts or managed service costs
3. Property-rich relationships: edge properties (e.g., `hop_order`, `hardcoded`, `action`) are query conditions, not just metadata
4. Security tooling precedent: the community of security engineers already using graph-based attack path analysis should have established patterns applicable to CERIP
5. Developer learning value: the query language and tooling should be worth knowing for future security architecture roles

## Options Considered

1. **Pure PostgreSQL with recursive CTEs** — pros: zero additional infrastructure (already required for CERIP), team familiarity, excellent for aggregation/reporting queries; cons: recursive CTEs for variable-length paths (PostgreSQL's `WITH RECURSIVE`) are verbose, require explicit cycle detection, and do not support relationship-property-based filtering natively; a 5-hop traversal with relationship-type constraints becomes a ~150-line SQL query; performance degrades significantly for dense graphs; no native graph visualization; the query logic becomes an application-level concern rather than a database-level one. Critically: the 10 attack patterns in Appendix B each require a different 3–6 hop traversal — implementing all 10 in recursive CTEs would produce unmaintainable SQL that obscures rather than expresses the security logic.

2. **Amazon Neptune** — pros: fully managed (no operational overhead), supports both Gremlin traversal and SPARQL, AWS-native (aligns with CERIP's AWS focus), scales beyond what a local Neo4j Community instance can handle; cons: no free tier and no local development emulator that matches production behavior (AWS provides a local Neptune emulator but it lags behind the managed service); minimum cost ~$0.10/hr for the smallest instance; requires VPC/networking configuration that adds setup friction; Gremlin is less expressive than Cypher for pattern matching (Neptune's OpenCypher support is newer and less proven); the operational burden of a managed service is a distraction from the security reasoning CERIP is built to develop. The key disqualifier: there is no meaningful way to run Neptune locally without cloud spend, which blocks rapid development iteration.

3. **Plain in-memory graph (NetworkX)** — pros: pure Python, zero infrastructure, extremely fast for small graphs, trivially integrated into the attack path engine; cons: no persistence (graph is rebuilt from raw data on every analysis run — unacceptable for a system that must diff risk posture over time); no declarative query language (traversal logic is Python code — harder to read, harder to test, harder to explain); no built-in tooling for visualization or development-time inspection; does not scale past ~100k nodes without memory issues; developing NetworkX expertise is not directly applicable to security architecture interview conversations about graph databases.

4. **Neo4j Community Edition (chosen)** — pros: Cypher is the most expressive and readable graph query language available — `MATCH (u:User)-[:CAN_ASSUME*1..3]->(r:Role {privileged: true}) RETURN u, r` directly expresses a privilege escalation query in a form that a Security Architect can read without knowing graph theory; BloodHound (the gold-standard Active Directory attack path tool) and Cartography (Lyft's AWS asset graph tool) both use Neo4j, establishing it as the community standard for security graph analysis; Community Edition is free, runs via Docker, and is fully functional for CERIP's lab scale; Cypher knowledge is transferable to BloodHound custom queries (a direct skill benefit for security architecture roles); strong documentation and community support; Neo4j Browser provides immediate development-time graph visualization without additional tooling.

## Decision

Use Neo4j Community Edition as CERIP's graph database. Run it locally via Docker during development. The Cypher query language is the primary interface for all graph traversal; no ORM or graph abstraction library is used (direct Cypher queries in the attack path engine make the security logic readable).

## Consequences

### This enables:
- Cypher variable-length path queries that directly express the 10 attack patterns in readable form
- Development-time graph visualization via Neo4j Browser (point browser at localhost:7474)
- Direct applicability of BloodHound's documented Cypher query patterns to CERIP's attack path detection
- Learning Cypher as a transferable skill (BloodHound custom queries, Cartography, other security graph tools use the same language)
- Zero cloud cost for local development and the Phase 0.5 lab

### This makes harder:
- Production deployment: Neo4j Community Edition has no clustering/HA; CERIP v1 accepts this constraint given it is a personal lab project, not a production system
- Schema migrations: while Neo4j is schema-optional (labels and properties can be added without migrations), index creation and constraint management still require careful coordination when the graph is live
- Cross-database transactions: operations that must atomically update both PostgreSQL and Neo4j require application-level coordination (write to PostgreSQL first, then Neo4j, with compensating action on failure)

### This explicitly forecloses (for now):
- **Neo4j Enterprise features:** RBAC, LDAP integration, multi-database, clustering, and advanced analytics procedures (GDS library full feature set) require Enterprise. CERIP does not need these for the lab.
- **Neptune/Cosmos DB portability:** Cypher is Neo4j-native; migrating to Neptune (Gremlin) or Cosmos DB (Gremlin/SPARQL) would require rewriting all attack path queries. This is an accepted constraint — Cypher expressiveness is worth the lock-in at this scale.

## Skill Developed

Graph database operations for security: writing Cypher queries that express multi-hop attack path patterns, understanding graph index strategies, and being able to compare graph database options against relational alternatives in a security context — a common interview discussion point for Security Architecture roles.

## Interview Angle

"What graph database did you use, and why that one over Amazon Neptune or just doing recursive CTEs in Postgres?"
