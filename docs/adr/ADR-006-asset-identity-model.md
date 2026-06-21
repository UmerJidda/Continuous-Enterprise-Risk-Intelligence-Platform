# ADR-006: Asset Identity Model — Stable IDs Across Scans

## Status
Proposed

## Context

The Discovery Engine runs repeatedly — at minimum daily, potentially more frequently. Each run enumerates the current state of the cloud environment and must reconcile what it finds with what is already in the graph. This requires answering three questions correctly:

1. **Identity:** How do I know that the EC2 instance I found in today's scan is the same node as the one written yesterday? (Stable primary key)
2. **Update:** If the instance's properties changed (e.g., a new IAM profile was attached), how do I update the node without losing its relationships?
3. **Deletion:** If the instance no longer appears in today's scan, has it been terminated, or did the scan fail to reach it? What do I do with its node?

Getting these wrong produces two failure modes:
- **Duplicate nodes:** Two `EC2` nodes for the same physical instance, each with partial relationships, producing incorrect traversal results and inflated risk scores
- **Ghost nodes:** A terminated instance remains in the graph as `confirmed: true` on attack paths, producing false-positive `RiskFinding` nodes that don't correspond to real exploitable resources

The identity model must be: stable across rescans (the same resource always maps to the same node), provider-native (uses the resource's own identity, not a CERIP-generated UUID), and soft-delete-aware (retains historical nodes rather than hard-deleting them).

## Options Considered

1. **CERIP-generated UUID as primary key** — pros: consistent across all cloud providers, no dependency on provider-specific ID formats; cons: requires a lookup step on every scan ("is there already a node for this ARN?"), breaks if the discovery engine runs twice and the mapping is lost, produces useless keys in the graph visualization (a UUID tells you nothing about the resource)

2. **ARN / full resource path as primary key (chosen)** — pros: ARNs are globally unique within an AWS account, stable for the life of the resource, human-readable (the ARN tells you the service, region, account, and resource name), and used by every AWS tool for resource identification; GCP uses a similarly structured full resource path (e.g., `//compute.googleapis.com/projects/my-project/zones/us-central1-a/instances/my-instance`); GitHub repos use `org/repo-name`; pros: primary key is the resource's native identity — no CERIP-specific mapping required; cons: ARN format is AWS-specific; GCP resource paths have a different structure; this is acceptable because the node label already differentiates the provider

3. **Composite key (provider + provider-specific ID)** — pros: handles provider differences explicitly; cons: adds a layer of indirection with no benefit over using the provider-native ID directly, since the graph already stores nodes by label (`:EC2`, `:GCE`, `:S3Bucket`) which implicitly encodes the provider

## Decision

Use the provider-native resource identifier as the primary key for graph nodes:

| Provider | Asset Type | Primary Key Property | Example Value |
|----------|------------|---------------------|---------------|
| AWS | EC2 | `instance_id` | `i-0a1b2c3d4e5f67890` |
| AWS | S3Bucket | `bucket_name` | `my-prod-bucket` |
| AWS | Lambda | `function_name` + `region` | `my-function::us-east-1` |
| AWS | Role | `role_arn` | `arn:aws:iam::123456789012:role/MyRole` |
| AWS | IAMPolicy | `policy_arn` | `arn:aws:iam::123456789012:policy/MyPolicy` |
| AWS | User | `user_arn` | `arn:aws:iam::123456789012:user/alice` |
| GCP | GCE | `instance_id` | GCP-assigned numeric ID |
| GCP | CloudStorage | `bucket_name` | `my-gcp-bucket` |
| GCP | ServiceAccount | `account_id` | `my-sa@my-project.iam.gserviceaccount.com` |
| GitHub | GitHubRepo | `org/repo_name` | `my-org/my-repo` |
| GitHub | Pipeline | `repo + workflow_file` | `my-org/my-repo::.github/workflows/deploy.yml` |

**Upsert semantics:** On each scan, the Discovery Engine uses Neo4j's `MERGE` operation keyed on the primary key property. If the node exists, its properties are updated (`SET` on changed properties). If it does not exist, it is created with `discovered_at` set to the current timestamp. This ensures idempotent writes — running the scanner twice produces the same graph state, not duplicate nodes.

**Cypher sketch (not executed):**
```cypher
MERGE (ec2:EC2 {instance_id: $instance_id})
ON CREATE SET ec2.discovered_at = $now, ec2.last_seen_at = $now, ec2.deleted_at = null
ON MATCH SET ec2.last_seen_at = $now,
             ec2.public_ip = $public_ip,
             ec2.iam_profile_arn = $iam_profile_arn
```

### Soft Delete vs. Hard Delete

When a resource disappears from a scan (absent from the API response), it could mean:
1. The resource was actually deleted
2. The scan failed to enumerate it (API throttling, insufficient permissions, transient error)
3. The resource was temporarily stopped (for EC2 instances in stopped state)

Hard-deleting the node on first absence would produce false-negative attack path results if the resource returns (re-creation detected as a new node) and would destroy investigative history for resources that were genuinely deleted.

**Decision: Soft delete with tombstone.** When a resource is absent from a scan, set `deleted_at` to the current timestamp. Do NOT delete the node or its relationships. The Attack Path Engine only matches nodes where `deleted_at IS NULL` when computing `confirmed: true` attack paths. Soft-deleted nodes and their historical relationships are retained indefinitely (future enhancement: retention policy ADR if graph size becomes a concern).

**Why soft delete has investigative value:** An EC2 instance that was part of a confirmed Critical attack path, was then terminated, still represents important security history. The audit question "was there ever an exploitable path to this S3 bucket?" can only be answered if the historical nodes are preserved. Additionally, pattern analysis across soft-deleted nodes can reveal whether resources are being created and destroyed rapidly (potential indicator of incident response — or of an attacker cleaning up after exploitation).

## Consequences

### This enables:
- Idempotent scan runs: running the Discovery Engine twice produces the same graph, not duplicates
- Stable node identity: ARN/provider-native IDs are meaningful to humans inspecting the graph
- Attack path history: soft-deleted nodes preserve the investigative record of historical exposures
- Re-creation detection: a resource with `deleted_at` set that reappears in a scan is flagged as a re-creation event (different `discovered_at` with the same primary key, cleared `deleted_at`)

### This makes harder:
- Handling renamed resources: if an IAM role is deleted and re-created with the same ARN but different permissions, the graph sees it as an update to the existing node, not a new node; the audit trail may not reflect the deletion gap. Mitigation: `deleted_at` + `discovered_at` properties together show the gap.
- S3 bucket names are globally reused (a deleted bucket name can be reclaimed by another AWS account); bucket names alone are not globally unique identifiers. The `AWSAccount -[:OWNS]-> S3Bucket` relationship provides the account context needed to disambiguate.

### This explicitly forecloses (for now):
- **Hard delete on absence:** The first time a resource is absent from a scan, it is tombstoned, not deleted. Hard delete is not implemented in v1.
- **Retention policy for soft-deleted nodes:** All tombstoned nodes are retained indefinitely in v1. A future ADR may introduce a retention/archival policy if graph size becomes a concern.

## Skill Developed

Cloud asset identity management: understanding provider-specific resource identification schemes (ARNs, GCP resource paths), idempotent graph write patterns with MERGE semantics, and the tradeoffs between hard and soft delete for security-relevant historical data.

## Interview Angle

"How does CERIP handle resources being created and deleted between scan runs — what happens to the attack paths that ran through a now-terminated EC2 instance?"
