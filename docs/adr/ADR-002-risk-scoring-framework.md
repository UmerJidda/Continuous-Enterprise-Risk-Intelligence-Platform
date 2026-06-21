# ADR-002: Risk Scoring Framework

## Status
Proposed

## Context

CERIP produces `RiskFinding` nodes with a numeric `score` and a `severity` band. The question is: what formula produces scores that accurately reflect real-world exploitability rather than theoretical severity, and how should that formula be justified against existing industry standards?

The most common existing standard is CVSS (Common Vulnerability Scoring System). CVSS is widely used, well-understood, and present in virtually every vulnerability scanner output. The question of "why not just use CVSS?" is a likely interview challenge and must be answered precisely.

**The core problem with CVSS for CERIP's use case:** CVSS scores a vulnerability in isolation. It has no concept of *environmental reachability* — a Critical CVSS finding (e.g., CVE with CVSS 9.8) on an EC2 instance that has no inbound network path, sits in an isolated VPC, and is accessible only by one admin user is lower real-world risk than a Medium CVSS finding (e.g., CVSS 5.5) on an internet-exposed EC2 instance with an attached role that has `s3:GetObject` access to a bucket containing production credentials — especially if that instance is two hops from a publicly accessible GitHub Actions pipeline. CVSS's Environmental score adjustment exists but is (a) rarely computed in practice and (b) still does not model *chained* attack paths across multiple resources.

CERIP's risk model must be:
1. **Reachability-aware:** A finding on an isolated asset scores lower than the same finding on an internet-exposed asset.
2. **Blast-radius-aware:** A finding that terminates at credentials or PII scores higher than one that terminates at a non-sensitive asset.
3. **Path-length-penalized:** Each hop an attacker must traverse reduces realistic probability of exploitation (more steps = more complexity, more opportunity for detection).
4. **Explainable:** Every score must decompose into Likelihood, Impact, and Reachability factors that can be explained to a Security Architect in plain language.

## Options Considered

1. **CVSS as-is** — pros: industry-standard, well-documented, widely understood; cons: no reachability model, no blast-radius model, scores vulnerabilities in isolation, Critical findings on isolated assets crowd out Medium findings on internet-exposed assets, not designed for multi-hop attack path scoring

2. **CVSS with Environmental Score adjustments** — pros: extends CVSS to include environmental context; cons: Environmental Score is rarely computed in practice (most tools report Base Score only), does not model chained paths, still single-asset scoring, would require per-asset CVSS Environmental Score configuration that is operationally burdensome

3. **Pure qualitative severity bands (Critical/High/Medium/Low)** — pros: simple, fast to implement; cons: no numeric score means no ranking within a severity band, no ability to answer "which of these 12 High findings is highest priority?", no mathematical justification for remediation prioritization

4. **Likelihood × Impact × Reachability (chosen)** — pros: reachability-aware by construction, blast-radius encoded in Impact, path-length penalty in the traversal_penalty exponent, decomposable into three explainable factors, works naturally with the graph schema (Reachability is computed from graph properties), max score of 25 provides meaningful differentiation within severity bands; cons: Likelihood and Impact values (1–5) are initially assigned by the Threat Modeling Engine based on ATT&CK technique prevalence — this introduces judgment calls that need to be documented and potentially calibrated over time

## Decision

Use the locked formula from Appendix C verbatim:

```
Risk = Likelihood × Impact × Reachability

Likelihood: 1–5 (ATT&CK technique prevalence + known abuse frequency for matched pattern)
Impact: 1–5 (data sensitivity of terminal asset + blast radius)

Reachability = base_exposure × (traversal_penalty ^ hop_count)

base_exposure:
  1.0  directly internet-exposed (public IP, public bucket, public Lambda)
  0.7  reachable from internet via one intermediary (e.g. behind a public ALB)
  0.4  internal only, reachable from a DMZ/less-trusted internal segment
  0.1  fully isolated — no inbound path discovered in the graph

traversal_penalty = 0.85 per additional hop beyond the entry point

Severity bands (max 25):
  Critical : score >= 15
  High     : score 10–14
  Medium   : score 5–9
  Low      : score < 5
```

**Worked example — AP-06 (Public EC2 → Role → S3 → SensitiveData):**
- Likelihood = 5 (cloud lateral movement via instance metadata is extremely common; well-documented in published breach reports)
- Impact = 5 (terminates at SensitiveData with `classification: "credentials"`)
- base_exposure = 1.0 (EC2 has `public_ip: true`)
- hop_count = 2 (EC2 → Role → S3Bucket; the SensitiveData STORES relationship is the terminal, not a traversal hop)
- Reachability = 1.0 × (0.85²) = 0.7225
- Risk = 5 × 5 × 0.7225 = **18.06 → Critical**

Any future change to this formula — including changing `traversal_penalty`, adjusting `base_exposure` tiers, or adding a new scoring dimension — requires an amendment to this ADR with a worked example showing how the change affects the AP-06 benchmark score.

## Consequences

### This enables:
- Ranking of findings within a severity band (two Critical findings can be compared by score: 18.06 vs. 16.40)
- Remediation prioritization: "fix the finding with the highest score" has a mathematical basis, not just intuition
- "What changed my risk posture this week?" answered by diffing current vs. previous RiskFinding scores
- ATT&CK integration: Likelihood values are grounded in ATT&CK technique prevalence data, making CERIP's scores traceable to public threat intelligence
- Clear answer to "why not CVSS?": CVSS scores vulnerabilities in isolation; this formula is environment-aware by construction

### This makes harder:
- Likelihood and Impact are assigned by the Threat Modeling Engine based on STRIDE + ATT&CK mappings; early in the project these assignments will be rough estimates that need calibration against real-world data
- Reachability depends on graph completeness — if discovery misses a network path (e.g., a security group rule that permits inbound traffic), the Reachability score will be lower than the true value (a "false low" risk score)
- Comparing CERIP scores to external CVSS scores requires translation; cannot directly compare "CERIP score 18" to "CVSS 9.8" without explanation

### This explicitly forecloses (for now):
- **Temporal risk decay:** A finding that has existed for 90 days without remediation might deserve a higher score than a fresh finding (e.g., it suggests an organizational blind spot). Time-decay/escalation factors are not in the v1 formula.
- **Asset business value weighting:** A database containing financial records might deserve a higher Impact multiplier than a database containing test data, even if both are classified as `SensitiveData`. Business-value weighting requires organizational context input that is out of scope for the lab environment.
- **Probability chain math (attack tree probabilities):** A more rigorous approach would model each hop's exploitation probability independently and multiply. This is more accurate but operationally complex and would make the formula opaque to practitioners. The traversal_penalty approximation is a deliberate simplification.

## Skill Developed

Security risk quantification: the ability to design and defend a risk scoring model that is environment-aware, reachability-sensitive, and explainable — and to articulate precisely why CVSS alone is insufficient for attack-path-aware security platforms.

## Interview Angle

"Why didn't you just use CVSS scores? How does your risk scoring model differ, and what does it catch that CVSS misses?"
