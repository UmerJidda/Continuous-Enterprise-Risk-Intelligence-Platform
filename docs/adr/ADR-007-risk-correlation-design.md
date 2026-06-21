# ADR-007: Risk Correlation Design — Path-Aware Prioritization

## Status
Proposed

## Context

Phase 6 builds the Risk Correlation Engine. Its job is to read the graph — which now contains `ThreatScenario` nodes (from Phase 3), `AttackPath` nodes (from Phase 5), and the Asset nodes they connect — and produce a final, prioritized `RiskFinding` for each significant risk cluster. This is harder than it sounds.

The naive approach is to take the `risk_score` already computed on each `AttackPath` node and surface the top N by score. The problem is that this produces a leaderboard, not a correlated risk view. Consider three findings in the same AWS account:

- **Finding A:** Isolated high-CVSS finding on an RDS instance (no network path discovered in the graph). risk_score = 12 (Likelihood 4 × Impact 4 × Reachability 0.7 = 11.2 → High). But the Reachability is 0.7 because the Threat Modeling Engine couldn't find the instance's inbound network path and defaulted to the second tier. In reality, it may be 0.1 (fully isolated). The score looks high.

- **Finding B:** A confirmed AP-06 chain (Public EC2 → Role → S3 → SensitiveData). risk_score = 18.06 → Critical. The attack path is confirmed: all hops exist, public_ip=true, the Role exists, the S3Bucket has SensitiveData. This is immediately exploitable.

- **Finding C:** A confirmed AP-08 chain where a pipeline hardcodes credentials that CAN_ASSUME a privileged Role that CAN_ACCESS three different production resources. risk_score = 14.8 → High. But this finding has three downstream resources affected — if the hardcoded credential is exploited, three separate production databases and one secrets store are reached.

A naive max() would surface Finding B (18.06) as the priority, which is correct. But the system should also recognize that Finding C, while lower raw score, has broader blast radius across multiple downstream resources. And Finding A, while numerically similar to Finding C, has no demonstrated path and may be a false high due to incomplete Reachability data.

The Risk Correlation Engine must:
1. **Prefer confirmed paths over isolated findings:** An `AttackPath` with `confirmed: true` outranks a `ThreatScenario` with no corresponding `AttackPath`, even if the `ThreatScenario`'s raw score is numerically higher.
2. **Amplify blast radius:** An `AttackPath` that chains through to multiple downstream resources should receive a `contributing_factors` amplifier, not just its base score.
3. **Decay unconfirmed/isolated findings:** A `ThreatScenario` that has no corresponding confirmed `AttackPath` should be surfaced at a lower priority, even if its Likelihood × Impact product is high.

## Options Considered

1. **max() of all scores** — simple, fast, produces wrong prioritization (isolated high-CVSS without reachability outranks confirmed exploitable path with moderate-CVSS); rejected

2. **sum() of all scores** — penalizes assets with many small findings vs. one large one; amplifies noise from low-confidence findings; produces scores that are not normalized and impossible to explain to stakeholders; rejected

3. **Path-confirmed-first with blast-radius amplification (chosen):** The Risk Correlation Engine applies the following logic:
   - All confirmed `AttackPath` nodes (`confirmed: true`) are ranked first, by `risk_score` descending
   - For each confirmed AttackPath, the engine counts the number of unique `SensitiveData` nodes reachable via the path's chain (including branches) and applies a `blast_radius_factor` = `1.0 + (0.1 × unique_downstream_sensitive_assets)` — each additional reachable sensitive asset adds 10% to the final score
   - Unconfirmed `ThreatScenario` nodes with no corresponding AttackPath are ranked second, with their score halved (a `confirmation_penalty` of 0.5) to reflect the absence of a demonstrated path
   - `RiskFinding` nodes are written with `contributing_factors[]` documenting which signal drove the score: `["AP-06: confirmed", "blast_radius: 3 sensitive assets", "reachability: 1.0 (public_ip)"]`

## Decision

The Risk Correlation Engine prioritizes confirmed attack paths over isolated findings, and amplifies confirmed paths with broader blast radius. This is a judgment call — it deliberately produces a different ranking than pure numeric score comparison. The reasoning:

A `confirmed: true` AttackPath means every node in the chain exists in the current environment, the properties are correct (public_ip=true, pinned="tag", hardcoded=true, etc.), and the Cypher pattern fully matched. This is a demonstrably exploitable path, not a theoretical one. A `ThreatScenario` with no confirmed path is a plausible threat that has not been demonstrated in the current graph state — it may be real, but it has not been validated.

Surfacing unconfirmed findings above confirmed ones would produce a risk dashboard where a high-Likelihood theoretical threat outranks a confirmed exploitable path — backwards from the actual security priority. The `confirmation_penalty` encodes this judgment explicitly: unconfirmed findings are worth investigating but not worth prioritizing over things you can prove are exploitable today.

**This is an explicit tradeoff, documented here so it can be re-examined:** The penalty may suppress real risks that the Attack Path Engine missed because no pattern covers them. Monitoring the rate of `ThreatScenario` nodes that are never matched to an `AttackPath` is a useful signal for pattern library gaps.

## Consequences

### This enables:
- Prioritization that reflects real exploitability: confirmed paths always top the list
- Blast-radius-aware scoring: a credential exposure that reaches 5 production assets scores higher than one that reaches 1
- Explainable findings: every `RiskFinding` has `contributing_factors[]` that answer "why is this the top priority?"
- Discovery of pattern library gaps: `ThreatScenario` nodes that persistently have no AttackPath match signal that a real risk may be undetected

### This makes harder:
- The `blast_radius_factor` formula is a judgment call (10% per additional sensitive asset) with no external reference; it needs calibration against real environments to verify it produces sensible rankings
- `confirmation_penalty` of 0.5 for unconfirmed findings is also a judgment call; too aggressive and real risks get buried, too lenient and the confirmed/unconfirmed distinction loses meaning
- Both factors must be documented in `contributing_factors[]` on every `RiskFinding` so that a Security Engineer can audit the calculation

### This explicitly forecloses (for now):
- **ML-based ranking:** Phase 6 does not use a learned ranking model. Ranking is deterministic and formula-based. Future enhancement: use historical confirmed/exploited path data to train a ranking signal.
- **Cross-path correlation ("these 3 paths share a common node — fixing one fixes all"):** The correlation engine does not yet compute shared-node remediation leverage. This is a high-value future enhancement (see product vision "if I fix one thing, how many paths does it block?").

## Skill Developed

Security risk correlation and prioritization design: the ability to design a multi-signal scoring system that accounts for path confirmation, blast radius, and reachability — and to defend the design as a deliberate tradeoff rather than an arbitrary formula.

## Interview Angle

"How does your platform decide what the top priority finding is when you have both a high-CVSS isolated vulnerability and a lower-CVSS but confirmed, multi-hop exploitable path?"
