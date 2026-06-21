# CERIP Security Graph Schema Specification v1

**Status: Locked.** This schema is the authoritative source for all node types, relationship types, and property definitions used in the CERIP knowledge graph. Changes require an ADR-001 amendment and a migration plan.

---

## Asset Nodes

These nodes represent real-world resources discovered by the Cloud Discovery and Pipeline Discovery engines. Every node in this table has a corresponding real-world object; if the object no longer exists, the node is tombstoned (see Schema Discipline: Soft Delete, below) rather than deleted.

| Node | Key Properties |
|------|---------------|
| `AWSAccount` | `account_id`, `alias` |
| `GCPProject` | `project_id`, `name` |
| `EC2` | `instance_id`, `public_ip` (bool), `vpc_id`, `iam_profile_arn` |
| `S3Bucket` | `bucket_name`, `public_access` (bool), `encryption` (bool) |
| `RDS` | `instance_id`, `public_accessible` (bool), `engine` |
| `Lambda` | `function_name`, `public_invoke` (bool), `execution_role_arn` |
| `GCE` | `instance_id`, `public_ip` (bool) |
| `CloudStorage` | `bucket_name`, `public_access` (bool) |
| `GitHubOrg` | `org_name` |
| `GitHubRepo` | `repo_name`, `org` |
| `Pipeline` | `name`, `platform` (`github_actions` / `gitlab_ci`), `repo` |
| `ExternalAction` | `name`, `pinned` (`sha` / `tag` / `branch`), `maintainer` |
| `User` | `identity_id`, `provider` (`aws` / `gcp` / `github`) |
| `Role` | `role_arn`, `privileged` (bool), `trust_policy` |
| `Group` | `group_id` |
| `ServiceAccount` | `account_id`, `provider` |
| `IAMPolicy` | `policy_id`, `actions[]`, `resources[]` |
| `Secret` | `secret_id`, `source` (`env_var` / `secrets_manager` / `hardcoded`) |
| `SensitiveData` | `label`, `classification` (e.g. `"PII"`, `"credentials"`, `"financial"`) |

**Common properties on all Asset nodes** (set by the Discovery engine, used for lifecycle management):
- `discovered_at`: timestamp of first discovery
- `last_seen_at`: timestamp of most recent scan in which this resource appeared
- `deleted_at`: timestamp when the resource was confirmed absent (null if still active)
- `pg_record_id`: UUID of the raw discovery record in PostgreSQL (for audit trail)

---

## Finding Nodes

Finding nodes are written by analysis phases, not by discovery. They split into two distinct cardinality classes:

- **Template nodes** (small, stable): defined once per pattern or threat category; written during system setup or when a new pattern/library entry is added. These are the canonical, asset-agnostic definitions.
- **Instance nodes** (large, growing): created every time a template is matched against specific real assets in the current environment. Each scan may produce new instances; old instances are not deleted but are marked `active: false` when no longer confirmed.

### Template Nodes

| Node | Key Properties | Written By |
|------|---------------|------------|
| `AttackPattern` | `pattern_id` (AP-01..AP-10), `name`, `description`, `graph_pattern_cypher_sketch`, `attck_mapping`, `base_likelihood` (1–5) | Phase 0 / pattern library (static) |
| `ThreatLibraryEntry` | `id`, `name`, `stride_category`, `applicable_component_types[]`, `mitre_mapping`, `description` | Phase 3 setup (static) |

### Instance Nodes

| Node | Key Properties | Written By |
|------|---------------|------------|
| `AttackPath` | `instance_id`, `detected_at`, `last_confirmed_at`, `active` (bool), `risk_score` | Phase 5 |
| `ThreatScenario` | `id`, `likelihood` (1–5), `impact` (1–5), `generated_at` | Phase 3 |
| `RiskFinding` | `id`, `title`, `severity`, `score`, `source`, `contributing_factors[]`, `generated_at`, `status`, `status_conflict` (bool) | Phase 6 |

Instance nodes connect to their templates via `INSTANCE_OF`:
- `(AttackPath)-[:INSTANCE_OF]->(AttackPattern)`
- `(ThreatScenario)-[:INSTANCE_OF]->(ThreatLibraryEntry)`
- `(ThreatScenario)-[:AFFECTS]->(Asset)`

**Note on AttackPath:** The `pattern_id` property that appeared on `AttackPath` in earlier drafts has been removed. The pattern identifier now lives on the `AttackPattern` template node; the instance carries only per-occurrence properties. To query all instances of AP-06: `MATCH (ap:AttackPath)-[:INSTANCE_OF]->(pat:AttackPattern {pattern_id: "AP-06"}) RETURN ap`.

**Note on ThreatScenario:** The `name`, `stride_category`, `description`, and `mitre_mapping` properties that appeared on `ThreatScenario` in earlier drafts have been moved to `ThreatLibraryEntry`. The instance node carries only asset-specific properties: `likelihood`, `impact`, `generated_at`, plus the relationships that tie it to its template and to the specific affected asset.

### RiskFinding Lifecycle

**Detection state** lives on `AttackPath` and `ThreatScenario` instances — objective, automatic, no human involved:
- `active` (bool): true if the instance was found on the most recent scan
- `detected_at` / `last_confirmed_at`: first and most-recent confirmation timestamps

**Triage state** lives on `RiskFinding` only — human judgment:

| Status | Meaning | Required Additional Properties |
|--------|---------|-------------------------------|
| `OPEN` | Default. No human decision made yet. | — |
| `ACCEPTED` | Human reviewed and consciously accepted the risk. | `accepted_by`, `accepted_reason`, `review_by_date` |
| `MITIGATED` | Human marked the underlying issue as fixed. | `mitigated_by`, `mitigated_at` |
| `FALSE_POSITIVE` | Human determined this is not a real/exploitable finding. | `marked_by`, `reason` |
| `EXPIRED` | Underlying asset or path no longer exists in the graph. Auto-transitioned by the system, not a human decision. | `expired_at` |

#### Status Conflict Rule

If a `RiskFinding` is marked `MITIGATED` by a human, but the next scan still shows the underlying `AttackPath` or `ThreatScenario` instance as `active: true`, the system does **not** silently auto-revert the human's status and does **not** silently trust it either. It sets `status_conflict: true` on the `RiskFinding` for human re-review.

This handles the realistic ambiguity: a compensating control may have been applied (the human is technically correct that risk is mitigated) versus an incomplete fix (the human is wrong and the path is still open). The system cannot distinguish these cases automatically and should not pretend to.

**Important:** Instance nodes are never updated in place by a new scan run. Each scan creates new instances with new timestamps. Historical nodes are retained for trend analysis. The most-recent `RiskFinding` per asset/path is what the UI surfaces by default; historical records are accessible for the "what changed this week?" query.

---

## Relationship Types

| Relationship | Used For |
|-------------|----------|
| `OWNS` | Account/Project ownership of assets (e.g., `AWSAccount -[:OWNS]-> EC2`) |
| `TRUSTS` | Trust policy relationships — role trust, cross-account trust (e.g., `Role -[:TRUSTS]-> AWSAccount`) |
| `DEPLOYS_TO` | Pipeline → target environment/asset; also User → Repo deploy relationship |
| `CAN_ASSUME` | Identity → Role (`sts:AssumeRole` rights — the identity can call AssumeRole for this role) |
| `CAN_PASS_ROLE` | Identity → Role (`iam:PassRole` rights — **distinct from `CAN_ASSUME`**; required for AP-01, AP-02; allows attaching the role to a resource without personally assuming it) |
| `CAN_ACCESS` | Identity/Role → resource (general access right; `action` specified as a relationship property) |
| `CAN_ACTION` | Identity → Policy/Resource, with `action` property (e.g. `iam:CreatePolicyVersion`) for IAM-API-specific escalation modeling where the action itself is the escalation mechanism |
| `HOSTS` | Container/cluster hosts workload; Pipeline hosts a Secret; `hardcoded: true/false` property differentiates hardcoded credentials from properly-managed ones |
| `CONNECTED_TO` | Network-level reachability between assets (e.g., EC2 in a VPC can reach RDS in same VPC) |
| `PART_OF` | Hierarchical membership (e.g., Workload `PART_OF` Namespace) |
| `MEMBER_OF` | User/Role `MEMBER_OF` Group |
| `STORES` | S3Bucket / CloudStorage → SensitiveData |
| `AFFECTS` | ThreatScenario → Asset (written by Phase 3; "this threat scenario applies to this asset") |
| `EXPLOITS` | AttackPath → ThreatScenario (written by Phase 5; "this attack path exploits this threat scenario") |
| `ENABLES` | A relationship or condition that enables an escalation step (e.g., a misconfiguration that makes an otherwise-blocked step possible) |
| `MITIGATES` | Control → ThreatScenario (future Phase — security controls that reduce a scenario's likelihood or impact) |
| `RELATES_TO` | Generic link for AttackPath ↔ Asset sequencing; use with `role: "start"`, `hop_order: N`, `hardcoded: true/false` properties to represent position in the chain |
| `INSTANCE_OF` | Detected instance → its template/pattern definition: `(AttackPath)-[:INSTANCE_OF]->(AttackPattern)`, `(ThreatScenario)-[:INSTANCE_OF]->(ThreatLibraryEntry)` |

**Relationship property convention:** Use relationship properties to add semantic context rather than creating a new relationship type for every nuance. For example, `RELATES_TO {role: "start"}` and `RELATES_TO {hop_order: 2}` are the same relationship type — the property differentiates them. See Schema Discipline section below.

---

## Canonical Traversal Example

This chain is the flagship attack path (AP-06: Public EC2 → Role → S3) and the primary test of graph schema correctness:

```
(User)-[:CAN_ACCESS]->(GitHubRepo)
                          |
                     [:DEPLOYS_TO]
                          |
                          ▼
                      (Pipeline)
                          |
                     [:DEPLOYS_TO]
                          |
                          ▼
                        (EC2)
                          |
                     [:CAN_ASSUME]
                          |
                          ▼
                        (Role)
                          |
                     [:CAN_ACCESS]
                          |
                          ▼
                      (S3Bucket)
                          |
                       [:STORES]
                          |
                          ▼
                    (SensitiveData)
```

**Cypher sketch** (not executed — for conceptual clarity only):
```cypher
MATCH path = (u:User)-[:CAN_ACCESS]->(r:GitHubRepo)
             -[:DEPLOYS_TO]->(p:Pipeline)
             -[:DEPLOYS_TO]->(ec2:EC2 {public_ip: true})
             -[:CAN_ASSUME]->(role:Role)
             -[:CAN_ACCESS]->(bucket:S3Bucket)
             -[:STORES]->(data:SensitiveData)
RETURN path
```

Every node type and relationship type in this schema exists because at least one of the 10 attack patterns in the Attack Path Library (AP-01 through AP-10) requires it. There are no speculative or future-proofing additions. Schema additions require an ADR-001 amendment and must cite the specific attack pattern that requires the new node or relationship.

---

## Schema Discipline

### Relationship Property Convention (vs. New Relationship Types)

A key design decision in this schema is the use of **relationship properties to differentiate context** rather than inventing a new relationship type for every semantic nuance.

For example: the `RELATES_TO` relationship is used to model an AttackPath's traversal sequence. Rather than creating `IS_START_OF`, `IS_HOP_1_OF`, `IS_HOP_2_OF` relationship types, a single `RELATES_TO` type carries `{role: "start"}`, `{hop_order: 1}`, `{hop_order: 2}` as properties. Similarly, `HOSTS {hardcoded: true}` differentiates a pipeline that hardcodes credentials from one that references a secrets manager — same relationship type, different property value.

**The reasoning:** Fewer relationship types means simpler traversal logic (the Attack Path Engine's pattern queries don't need to enumerate a combinatorial explosion of relationship types), fewer graph schema migrations as the system evolves, and cleaner Cypher queries. The tradeoff is that property-qualified traversals are slightly more verbose in Cypher (`-[:RELATES_TO {role: "start"}]->` vs. `-[:IS_START_OF]->`), and tooling that filters on relationship type alone (e.g., some graph visualization tools) loses semantic granularity. For CERIP's use case — programmatic traversal via the Attack Path Engine — the simplicity wins over the verbosity.

**When to add a new relationship type instead:** When the semantic difference changes the traversal pattern fundamentally. `CAN_ASSUME` and `CAN_PASS_ROLE` are separate types (not a single `HAS_IAM_RIGHT {action: "assume"}`) because they represent different exploitation mechanics: `CAN_ASSUME` means the identity can become the role; `CAN_PASS_ROLE` means the identity can attach the role to a resource they control — a different escalation path requiring different detection logic.

### Property vs. Relationship for Entity References

A property whose value is just an identifier referencing another conceptually distinct entity (e.g. the original `pattern_id` field on `AttackPath`) is a signal that a relationship was needed instead of a property. This schema was corrected to replace such fields with explicit `INSTANCE_OF` relationships, separating static template/definition nodes (small, stable cardinality) from dynamic detected-instance nodes (large, growing cardinality, re-evaluated every scan). The rule of thumb: if you find yourself writing `WHERE node.some_id = "AP-06"` across a JOIN-like hop, that hop should be a graph relationship, not a string property match.

### Soft Delete Policy

When a resource disappears from a discovery scan (e.g., an EC2 instance is terminated), its node is **not deleted** from the graph. Instead, `deleted_at` is set to the current timestamp and `last_seen_at` is no longer updated. The Attack Path Engine only considers nodes where `deleted_at IS NULL` when computing confirmed attack paths. The historical node and its relationships are retained because:
1. Attack path history has investigative value — a path that was exploitable last week and is now "fixed" by deleting the EC2 instance is important to know about.
2. Soft-deleted nodes can be used to detect resource re-creation (same `instance_id`, new `discovered_at`, `deleted_at` was previously set).
3. Hard deletes would break historical `RiskFinding` nodes that reference the deleted node by ID.
