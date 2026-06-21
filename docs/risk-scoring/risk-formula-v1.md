# CERIP Risk Scoring Formula v1

**Status: Locked.** Changes to this formula require an ADR-002 amendment with a worked example showing how the change affects the AP-06 benchmark score (18.06 → Critical).

---

## Formula

```
Risk = Likelihood × Impact × Reachability
```

Maximum possible score: **25.0** (Likelihood 5 × Impact 5 × Reachability 1.0, achieved by AP-10).

---

## Factor Definitions

### Likelihood (1–5)

Derived from MITRE ATT&CK technique prevalence and known real-world abuse frequency for the attack pattern matched.

| Score | Meaning |
|-------|---------|
| 5 | Technique appears frequently in reported cloud incidents; trivially exploitable by automated tools or low-skill attackers; documented in multiple public breach reports |
| 4 | Technique appears in multiple documented incidents or is actively exploited by known threat actors in cloud environments |
| 3 | Technique is documented and used in the wild but less frequently observed in cloud environments; typically requires moderate attacker skill |
| 2 | Technique is theoretically viable, has published PoC or CTF writeup, but limited observed real-world exploitation |
| 1 | Technique requires significant attacker capability, specialized knowledge, or rarely-observed environmental conditions |

Likelihood values are set per attack pattern in the Attack Path Library (AP-01 through AP-10) and reviewed when the ATT&CK Cloud Matrix is updated. Changes to Likelihood assignments require updating the relevant AP-XX.md file and noting the rationale.

### Impact (1–5)

Derived from the data sensitivity classification of the terminal asset in the attack path, and the blast radius — how many other assets the attacker can reach from there.

| Score | Meaning |
|-------|---------|
| 5 | Path terminates at SensitiveData with classification `"credentials"`, `"PII"`, or `"financial"`; OR at a Role with `privileged: true` that grants admin access to the full account; blast radius covers multiple production assets |
| 4 | Path terminates at SensitiveData with moderate classification; OR at a Role with significant (non-admin) access to production resources |
| 3 | Path terminates at a non-sensitive production asset that could be used as a pivot point for further attack |
| 2 | Path terminates at an internal non-production asset with limited blast radius |
| 1 | Path terminates at an asset with minimal security significance; exploitation yields little attacker value |

Impact is computed by the Risk Correlation Engine (Phase 6) at the time the `RiskFinding` node is created, based on the properties of the terminal node in the matched attack path.

### Reachability (0.0–1.0)

Reachability models how accessible the entry-point asset is to an attacker, and how much traversal the attacker must perform to reach the sensitive terminal asset.

```
Reachability = base_exposure × (traversal_penalty ^ hop_count)
```

#### base_exposure

| Value | Condition |
|-------|-----------|
| 1.0 | Directly internet-exposed: `public_ip: true` on EC2/GCE, `public_access: true` on S3Bucket/CloudStorage, `public_invoke: true` on Lambda |
| 0.7 | Reachable from internet via one intermediary (e.g., behind a public ALB, behind an API Gateway with authentication) |
| 0.4 | Internal only, but reachable from a DMZ or less-trusted internal network segment |
| 0.1 | Fully isolated: no inbound path discovered in the graph; asset is in a private subnet with no public-facing ingress |

If multiple base_exposure conditions apply (e.g., an EC2 with a public IP also behind an ALB), use the **highest applicable value** (1.0 in this example — the public IP is the direct exposure).

#### traversal_penalty

```
traversal_penalty = 0.85
```

Each additional hop beyond the entry point reduces realistic reachability by approximately 15%. This reflects the real-world reality that each traversal hop requires a successful API call or exploitation step that introduces additional detection opportunity and failure probability for the attacker.

#### hop_count

The number of traversal steps beyond the entry-point asset to reach the terminal sensitive asset.

| Pattern | Entry Point | Terminal | hop_count |
|---------|------------|----------|-----------|
| AP-10 | S3Bucket (public) | SensitiveData (direct) | 0 |
| AP-06 | EC2 (public_ip) | SensitiveData (via Role + S3Bucket) | 2 |
| AP-07 | Lambda (public_invoke) | Secret (via Role) | 2 |
| AP-05 | User | Role (2-hop chain) | 2 |
| AP-08 | Pipeline | Asset (via Secret) | 1 |

Note: the `STORES` relationship (S3Bucket → SensitiveData) is the terminal step and is NOT counted as a traversal hop. It is the destination, not a step on the way to the destination.

---

## Severity Bands

| Band | Score Range | Meaning |
|------|-------------|---------|
| Critical | ≥ 15 | Immediately exploitable, high-impact; remediate within 24–48 hours |
| High | 10–14 | Exploitable with moderate attacker capability; remediate within 1 week |
| Medium | 5–9 | Exploitable under specific conditions; remediate within 1 month |
| Low | < 5 | Low exploitability or low impact; remediate when convenient |

---

## Worked Examples

### Example 1 — AP-06 (Benchmark): Public EC2 → Role → S3 → SensitiveData

```
Likelihood  = 5   (IMDS credential theft is extremely common; see T1552.005)
Impact      = 5   (terminates at SensitiveData with classification: "credentials")
base_exposure = 1.0  (EC2 has public_ip: true)
traversal_penalty = 0.85
hop_count   = 2   (EC2 → Role → S3Bucket; SensitiveData is terminal, not a hop)
Reachability = 1.0 × (0.85²) = 1.0 × 0.7225 = 0.7225

Risk = 5 × 5 × 0.7225 = 18.0625  →  Critical
```

### Example 2 — AP-10 (Maximum Score): Public S3 Bucket → SensitiveData

```
Likelihood  = 5   (zero skill required; automated scanners actively find public buckets)
Impact      = 5   (SensitiveData directly accessible)
base_exposure = 1.0  (S3Bucket has public_access: true)
traversal_penalty = 0.85
hop_count   = 0   (bucket IS the entry point; SensitiveData is directly accessible)
Reachability = 1.0 × (0.85⁰) = 1.0 × 1.0 = 1.0

Risk = 5 × 5 × 1.0 = 25.0  →  Critical (maximum possible score)
```

### Example 3 — AP-07: Public Lambda → Role → Secret

```
Likelihood  = 4   (Lambda misconfiguration is common but less universal than EC2 exposure)
Impact      = 5   (Secret with classification: "credentials" enables further access)
base_exposure = 1.0  (Lambda has public_invoke: true)
hop_count   = 2   (Lambda → Role → Secret)
Reachability = 1.0 × (0.85²) = 0.7225

Risk = 4 × 5 × 0.7225 = 14.45  →  High
```

### Example 4 — AP-05 (isolated): AssumeRole Chain, internal-only entry

```
Likelihood  = 4   (cross-account role trust misconfiguration is common)
Impact      = 4   (Role B has access to production RDS, not SensitiveData directly)
base_exposure = 0.1  (initial User is fully isolated — internal console access only, no internet exposure discovered)
hop_count   = 2   (User → Role A → Role B)
Reachability = 0.1 × (0.85²) = 0.1 × 0.7225 = 0.07225

Risk = 4 × 4 × 0.07225 = 1.156  →  Low
```

This example illustrates why reachability matters: AP-05 with an isolated internal user has the same Likelihood and Impact as the same pattern with an internet-exposed entry point, but the risk score drops from ~11.5 to ~1.2 because the attacker cannot reach the entry point from the internet. This is the formula's most important feature: it prevents risk rankings from being dominated by theoretical threats against isolated assets.

---

## Amendment Policy

Any change to this formula — including:
- Adjusting `traversal_penalty` (currently 0.85)
- Changing `base_exposure` tier values
- Modifying severity band thresholds
- Adding a new scoring dimension (e.g., time-in-environment weighting)

...requires an ADR-002 amendment with:
1. The proposed change stated precisely
2. A worked example showing the AP-06 benchmark score under the new formula (for calibration)
3. The reasoning for why the change improves scoring accuracy
4. At least one example where the old formula produced a wrong result that the new formula corrects

---

## Standing Interview Question

> "Why didn't you just use CVSS scores?"

CVSS scores a vulnerability in isolation, with no concept of environmental reachability or chained blast radius. A Critical CVSS score on an isolated internal asset is lower real-world risk than a Medium CVSS score on an internet-exposed asset with a privilege escalation path to sensitive data. This formula is environment-aware by construction: Reachability is computed from actual graph properties (public_ip, public_access, network paths), and the blast radius is encoded in Impact. The result is a score that reflects exploitability in *this specific environment*, not vulnerability severity in the abstract.
