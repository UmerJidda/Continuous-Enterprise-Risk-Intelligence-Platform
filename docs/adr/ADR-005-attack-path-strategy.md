# ADR-005: Attack Path Detection Strategy — Pattern-Based, Scope-Locked at 10

## Status
Proposed

## Context

Phase 5 builds the Attack Path Engine. Its job is to examine the security graph and determine which multi-hop chains from attacker-accessible entry points to sensitive resources are exploitable. There are two fundamentally different approaches to this problem:

**Approach A — Unbounded graph traversal ("find all paths"):** Enumerate every path from every internet-exposed node to every `SensitiveData` or privileged `Role` node, up to some maximum hop count. This is what tools like BloodHound's "Find Shortest Paths to Domain Admins" do — they compute all shortest paths between a start set and an end set without specifying what the intermediate hops must look like.

**Approach B — Pattern-based detection:** Define a fixed set of known attack patterns (e.g., "User has iam:PassRole on a privileged Role AND ec2:RunInstances on the account") and write specific Cypher queries that detect each pattern. Only confirm an `AttackPath` node if the pattern matches.

The decision between these is not obvious — both are valid for real security tools. But for CERIP specifically, pattern-based detection is the right choice for three distinct reasons (performance, false-positive risk, and learning value), and the scope is locked at exactly 10 patterns until all 10 are fully detected against the Phase 0.5 lab.

## Options Considered

1. **Unbounded graph traversal (reject)** — pros: discovers attack paths that aren't in the pattern library, more comprehensive in theory, requires no pattern authoring; cons for CERIP specifically:
   - **Performance:** Variable-length path queries on a densely connected IAM graph (e.g., `MATCH p = (a)-[*1..8]->(b:SensitiveData) RETURN p`) can return millions of paths for even moderate-sized environments; without tight constraints on relationship types at each hop, the query space explodes
   - **False positives:** A path like `User → S3Bucket → SensitiveData` via `CAN_ACCESS → STORES` is technically a "path to SensitiveData" but may be completely expected and authorized; pattern-based detection allows encoding the *conditions* that make a path suspicious (e.g., public_ip=true on the entry point, or a privilege escalation step in the middle)
   - **Learning value:** Writing 10 specific Cypher pattern queries that encode real-world IAM exploitation chains develops understanding of those chains far more deeply than running an all-paths algorithm

2. **Pattern-based detection, scope-locked at 10 (chosen)** — pros: each pattern encodes a specific, well-documented exploitation technique (AP-01 through AP-10 are all real attack patterns with published CVE/PoC precedent); Cypher queries are readable and auditable; false-positive rate is controlled because each pattern includes the specific property conditions that make it exploitable (e.g., `{public_ip: true}`, `{pinned: "tag"}`); adding a new pattern requires a deliberate decision and an updated ADR, not just a query parameter change; the 10-pattern scope is achievable in Phase 5 without requiring pattern authoring to become an ongoing research project; cons: misses attack paths not covered by the pattern library (acknowledged limitation, not a bug — the constraint is intentional)

3. **Machine learning / graph anomaly detection** — pros: can detect novel paths not in any library; cons: requires labeled training data (what is "anomalous" must be defined), model explainability is poor (can't answer "why is this a risk?"), not interview-relevant for the target profile, and would make the Attack Path Engine a machine learning project rather than a security engineering project

## Decision

Use pattern-based detection exclusively. Implement exactly 10 patterns (AP-01 through AP-10 from Appendix B) as individual Cypher query functions in the Attack Path Engine. Each match produces an `AttackPath` instance node connected via `INSTANCE_OF` to the corresponding `AttackPattern` template (e.g., `AttackPattern {pattern_id: "AP-06"}`). An 11th pattern is not added until all 10 are validated with zero false positives against the Phase 0.5 lab.

**Why the scope lock matters:** Without a hard constraint, the pattern library expands to 15, then 25, then "just one more" indefinitely, and Phase 5 never delivers a working end-to-end system. The scope lock is not a statement that 10 patterns are sufficient for production — it is an engineering discipline mechanism for delivering a working, fully-tested system before expanding scope.

### Phase 4 / Phase 5 Boundary for AP-08 (Pipeline Secret Exposure)

AP-08 requires special clarification because it spans two phases:

- **Phase 4 (Pipeline Discovery):** The pipeline worker scans GitHub Actions / GitLab CI YAML files, detects hardcoded credentials, and creates the `HOSTS {hardcoded: true}` relationship between the `Pipeline` node and a `Secret` node. This is a *discovery* action — Phase 4 is responsible for it.
- **Phase 5 (Attack Path Engine):** The Attack Path Engine reads the `Pipeline -[:HOSTS {hardcoded:true}]-> Secret` relationship and asks: "What can this Secret reach? Does it grant access to a `Role` via `CAN_ASSUME`? Does the Role have `CAN_ACCESS` to a production resource?" If yes, an `AttackPath` node is written for AP-08 with the full chain. This is an *analytical* action — Phase 5 is responsible for it.

The Phase 4 finding ("there is a hardcoded secret") is not itself an `AttackPath`. It becomes one only when Phase 5 can demonstrate what the secret reaches. This distinction matters: a hardcoded secret in a decommissioned repo with no live infrastructure relationships is a Policy finding (Medium), not an AttackPath (Critical). Phase 5's job is to compute the difference.

## Consequences

### This enables:
- Deterministic, auditable attack path detection: every `confirmed: true` AttackPath node has a corresponding Cypher pattern that explains exactly why it was flagged
- Zero false positives within the pattern library (each pattern encodes the specific exploitability conditions, not just graph topology)
- Clear scope boundary for Phase 5: "done" means all 10 patterns fire correctly against the lab, zero false positives, zero false negatives on the lab scenarios
- Deep understanding of 10 real IAM/cloud exploitation techniques through the act of encoding them as Cypher queries

### This makes harder:
- Paths outside the library are invisible: an attacker who exploits a novel technique not in AP-01..AP-10 would not be detected; this is the known and accepted limitation of the pattern-based approach
- Adding new patterns requires Cypher query authoring, testing against the lab, and an ADR update — the governance overhead is intentional but real

### This explicitly forecloses (for now):
- **Unbounded path discovery:** "Find all paths to SensitiveData" is not implemented in v1. Acknowledged as a future enhancement.
- **Dynamic pattern generation:** The engine does not auto-generate patterns from threat intelligence feeds. Patterns are authored by a human with security domain knowledge.
- **An 11th pattern before all 10 work:** This is a hard rule, not a guideline. If AP-07 doesn't fire correctly, AP-11 doesn't get written.

## Skill Developed

Attack path modeling: the ability to encode real-world IAM privilege escalation techniques as graph traversal patterns, understand the exploitability conditions for each pattern, and reason about the tradeoffs between pattern-based and algorithmic attack path discovery.

## Interview Angle

"How does your Attack Path Engine work — does it just enumerate all graph paths, or does it do something smarter? Why did you make that choice?"
