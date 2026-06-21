# CERIP High-Level Architecture

## Component Diagram

```
┌─────────────────────────────────────────────────────────────────┐
│                          React UI                               │
│              (display only — no business logic)                 │
└───────────────────────────┬─────────────────────────────────────┘
                            │  HTTP / REST
┌───────────────────────────▼─────────────────────────────────────┐
│                     FastAPI (API Layer)                         │
│        (request validation, auth, orchestration only)           │
└───┬──────────────────────────────┬────────────────────────────┬─┘
    │                              │                            │
    ▼                              ▼                            ▼
┌───────────┐              ┌────────────┐               ┌───────────┐
│PostgreSQL │              │   Neo4j    │               │   Redis   │
│           │              │            │               │           │
│ Raw asset │              │  Security  │               │ Job queue │
│ metadata  │              │  knowledge │               │   Cache   │
│ Audit log │              │  graph     │               │(ephemeral)│
│ Raw finds │              │ (analytic  │               └───────────┘
└───────────┘              │  core)     │
                           └────────────┘
                                 ▲
                     ┌───────────┴────────────────────────────────────┐
                     │         Discovery & Analysis Engines           │
                     │              (async workers via Redis queue)   │
                     │                                                │
                     │  ┌──────────────────────────────────────────┐ │
                     │  │  AWS Discovery Worker           (Phase 2)│ │
                     │  │  GCP Discovery Worker           (Phase 2)│ │
                     │  │  GitHub/GitLab Pipeline Worker  (Phase 4)│ │
                     │  │  Threat Modeling Engine         (Phase 3)│ │
                     │  │  Attack Path Engine             (Phase 5)│ │
                     │  │  Risk Correlation Engine        (Phase 6)│ │
                     │  │  AI Advisor (RAG)               (Phase 7)│ │
                     │  └──────────────────────────────────────────┘ │
                     │                   │                           │
                     │      ┌────────────┼──────────────────┐        │
                     │      │            │                  │        │
                     │      ▼            ▼                  ▼        │
                     │  ┌───────┐  ┌──────────┐   ┌──────────────┐  │
                     │  │  AWS  │  │   GCP    │   │GitHub/GitLab │  │
                     │  │  APIs │  │   APIs   │   │    APIs      │  │
                     │  │(rdonly│  │ (rdonly) │   │  (rdonly)    │  │
                     │  └───────┘  └──────────┘   └──────────────┘  │
                     └────────────────────────────────────────────────┘
```

---

## Logical Layers

### Layer 1: Presentation (React)

The React frontend is a display layer only. It renders data returned by the API — risk findings, attack path visualizations, graph traversal results, scan history — and allows users to trigger scans or filter findings. It contains no business logic, no risk scoring, and no direct database connections. All state is server-side; the UI is stateless and replaceable. This constraint is intentional: keeping the UI thin means the intelligence lives in the graph and the scoring engine, where it can be tested, reasoned about, and demonstrated independently of any frontend framework.

The React layer does NOT: compute risk scores, traverse the graph, make decisions about severity, cache findings locally, or communicate directly with Neo4j, PostgreSQL, or Redis.

### Layer 2: API (FastAPI)

The FastAPI layer handles HTTP routing, request validation (Pydantic schemas), authentication (when added in a later phase), and orchestration — meaning it translates an incoming request ("run a scan of account X") into a job enqueued on the Redis queue, then returns a job ID. It does not perform analytical work. Risk scoring, graph traversal, and attack path detection all happen in Layer 3.

The API layer does NOT: traverse the graph, score risks, apply threat models, or contain any domain-specific security reasoning. If you find yourself writing graph traversal logic in a FastAPI route handler, it belongs in a Layer 3 engine instead.

### Layer 3: Risk Intelligence (Discovery, Threat Modeling, Attack Path, Risk Correlation Engines)

This is where all actual security reasoning occurs. Layer 3 is composed of async worker processes that consume jobs from the Redis queue, read and write Neo4j directly, and write raw structured findings to PostgreSQL. Each engine has a clearly bounded responsibility:

- **Discovery Engines (AWS, GCP, GitHub/GitLab):** Enumerate real-world assets and relationships; write Asset nodes and edges to Neo4j; write raw discovery metadata to PostgreSQL as the source-of-record.
- **Threat Modeling Engine:** Reads the graph, applies STRIDE categories to node types, maps to MITRE ATT&CK techniques, writes `ThreatScenario` nodes and `AFFECTS` relationships.
- **Attack Path Engine:** Reads Asset nodes, ThreatScenario nodes, and their relationships; matches against the 10 locked pattern library (AP-01 through AP-10); writes `AttackPath` nodes and `EXPLOITS` / `RELATES_TO` relationships.
- **Risk Correlation Engine:** Reads AttackPath nodes, ThreatScenario nodes, and the assets they touch; applies the Likelihood × Impact × Reachability formula (Appendix C); writes `RiskFinding` nodes.

Layer 3 does NOT: serve HTTP requests, render UI, write to PostgreSQL for analytical state (only Neo4j holds analytical findings), or call external APIs directly — it reads from the graph that Discovery already populated.

### Layer 4: Data Storage (PostgreSQL + Neo4j + Redis)

Three storage systems with non-overlapping responsibilities:

**PostgreSQL** is the system of record for raw discovery data (the flattened asset inventory as returned by AWS/GCP APIs), scan history, audit logs, and raw finding payloads. It does not hold relationship state or analytical findings. It is the source you would restore from if the graph needed to be rebuilt from scratch.

**Neo4j** is the system of record for all relationships, analytical state, and findings. Every `ThreatScenario`, `AttackPath`, and `RiskFinding` node lives here. Every traversal query — "what paths run through this EC2 instance?" — runs against Neo4j. The graph schema is defined in `docs/architecture/graph-schema.md` and Appendix A. PostgreSQL and Neo4j are not duplicated: PostgreSQL stores raw asset data and references Neo4j node IDs; Neo4j references PostgreSQL record IDs where the full raw payload lives. They are complementary, not redundant.

**Redis** is ephemeral. It holds the job queue (workers pull jobs, acknowledge completion, and the data is gone) and short-lived caches (e.g., a 5-minute cache on a frequently-queried risk summary). Nothing in Redis should be considered durable. If Redis is flushed, no findings are lost — they are in Neo4j and PostgreSQL.

This split is a deliberate architectural decision (see ADR-001, ADR-003): graph traversal queries on relational data require recursive CTEs or multiple JOINs that become unmanageable past 3–4 hops; Neo4j's Cypher is purpose-built for this pattern.

### Layer 5: External Systems (AWS, GCP, GitHub, GitLab APIs)

CERIP reads from external systems; it never writes to them in v1. Discovery workers call AWS APIs (boto3), GCP APIs, and GitHub/GitLab REST APIs with read-only credentials, enumerate resources and IAM configurations, and translate the results into graph nodes and relationships. The external APIs are treated as append-only sources of truth about the real world; CERIP's graph is a derived, queryable representation of that truth.

CERIP does NOT: create, modify, or delete resources in AWS, GCP, GitHub, or GitLab. It does not push findings back to source control, open pull requests, or modify IAM policies as remediation actions. All remediation is advisory — surfaced to a human for action.

---

## Risk Flow Diagram

This diagram traces a single piece of data from first discovery through final risk finding. Each arrow is annotated with the phase that builds it.

```
External API (AWS/GCP/GitHub)
         │
         │  [Phase 2] Discovery Engine polls API
         ▼
  PostgreSQL: raw asset record written
         │
         │  [Phase 2] Graph Builder creates node + relationships in Neo4j
         ▼
  Neo4j: Asset node created
  (e.g., EC2 node with public_ip=true, with CAN_ASSUME → Role → CAN_ACCESS → S3Bucket → STORES → SensitiveData)
         │
         │  [Phase 3] Threat Modeling Engine reads graph, applies STRIDE + ATT&CK
         ▼
  Neo4j: ThreatScenario node written, AFFECTS relationship to EC2 node
         │
         │  [Phase 5] Attack Path Engine reads graph (assets + threats),
         │            matches AP-06 pattern (Public EC2 → Role → S3)
         ▼
  Neo4j: AttackPath instance node written (active=true, risk_score=18.06)
         INSTANCE_OF relationship: AttackPath → AttackPattern {pattern_id: "AP-06"}
         EXPLOITS relationship: AttackPath → ThreatScenario
         RELATES_TO relationships: AttackPath → EC2 (role:start), → Role (hop_order:1), → S3Bucket (hop_order:2)
         │
         │  [Phase 6] Risk Correlation Engine reads graph
         │            (assets + threats + attack paths)
         │            applies: Likelihood × Impact × Reachability
         ▼
  Neo4j: RiskFinding node written (score=18.06, severity=Critical, contributing_factors=[...])
         │
         │  [Phase 1] FastAPI reads RiskFinding from Neo4j, serves to UI
         ▼
  React UI: RiskFinding surfaced to Security Architect
```

**Phase annotations:**
- Arrow 1 (API → PostgreSQL): Phase 2 — Cloud Discovery
- Arrow 2 (PostgreSQL → Neo4j Asset node): Phase 2 — Graph Builder
- Arrow 3 (Asset node → ThreatScenario node): Phase 3 — Threat Modeling Engine
- Arrow 4 (ThreatScenario → AttackPath node): Phase 5 — Attack Path Engine
- Arrow 5 (AttackPath → RiskFinding node): Phase 6 — Risk Correlation Engine
- Arrow 6 (RiskFinding → UI): Phase 1 — API + Frontend (structural scaffolding)

---

## System of Record Clarification

> **PostgreSQL is the system of record for raw discovery data and audit history. Neo4j is the system of record for relationships, analysis state, and findings (ThreatScenario, AttackPath, RiskFinding nodes). These are not duplicated; PostgreSQL stores what Neo4j references by ID, not full copies.**

A concrete example: when the AWS Discovery worker finds an EC2 instance, it writes the full `describe_instances` API response (JSON) to a PostgreSQL table with a generated UUID. It then creates an `EC2` node in Neo4j with `instance_id`, `public_ip`, `vpc_id`, and `iam_profile_arn` properties — the subset of fields needed for graph traversal — plus a `pg_record_id` property pointing to the PostgreSQL row. The full raw API response is not duplicated into Neo4j; it lives in PostgreSQL where it can be audited, diffed across scans, or used to rebuild the graph if needed.

Analytical state (ThreatScenario scores, AttackPath confirmations, RiskFinding scores) is never written to PostgreSQL. It lives entirely in Neo4j, because it requires graph traversal to compute and graph relationships to represent accurately. Querying "which RiskFindings are connected to this EC2 instance via two or fewer hops" is a graph query, not a SQL query.
