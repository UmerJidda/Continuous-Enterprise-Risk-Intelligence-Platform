# CERIP Product Vision

## Mission — Continuous Enterprise Risk Intelligence

CERIP answers a single question in real time: **"What is my highest-risk attack path right now, and what changed since yesterday?"**

Existing security tools produce findings. CERIP produces intelligence: a continuously updated, graph-structured model of how assets, identities, pipelines, and data relate to each other, with every relationship scored by exploitability and blast radius. Where a CSPM gives you a list of misconfigurations, CERIP gives you a ranked chain — from attacker-controlled entry point through lateral movement to sensitive data — anchored to your specific environment and updated every time your infrastructure changes. The platform is built around one architectural thesis: security risk is a *graph problem*, not a table problem, and the tools that fail to model it as one will always produce disconnected, unranked noise.

---

## Problem Statement — Why Existing Tools Fail

**CSPM tools lack business context and blast-radius awareness.** A tool like Prisma Cloud or Wiz can tell you that an S3 bucket is publicly accessible. What it cannot tell you is whether that bucket holds PII, whether it sits at the end of a three-hop lateral movement chain starting from a compromised GitHub Actions workflow, or whether fixing it would block five other attack paths simultaneously. Every finding is scored in isolation — there is no model of "what does this resource connect to?"

**CIEM and IAM tools detect over-permission but not exploitable paths.** Tools like AWS IAM Access Analyzer or Ermetic identify excessive permissions (e.g., a Lambda execution role with `s3:*`). They do not model whether that role is reachable from an internet-exposed entry point, whether a privilege escalation path leads to it, or what sensitive data the role can actually reach at the end of the chain. Over-permission detection without reachability analysis produces alert fatigue: engineers get hundreds of "too permissive" findings with no way to distinguish the one that is actively exploitable.

**Threat models go stale the instant architecture changes.** STRIDE diagrams and threat model documents are created once — usually at design time — and are never updated when a new Lambda is deployed, a new IAM role is created, or a CI/CD pipeline is modified. A threat model that was accurate six months ago says nothing about the attack surface introduced last Tuesday. The consequence is that security architects are making decisions against a model of a system that no longer exists.

**CI/CD security findings live in a silo, disconnected from cloud and IAM posture.** A tool like Semgrep or Checkov running in a pipeline finds a hardcoded credential in a YAML file. That finding lives in the pipeline tool's dashboard. Nowhere in the organization's security tooling is the question answered: *"What can that credential actually reach? Does it have access to a production database? Does it grant IAM rights that enable further escalation?"* The pipeline finding and the cloud findings are never correlated, so the blast radius of the exposure is never computed.

---

## User Personas

**Primary: Security Architect**
A Security Architect comes to CERIP to answer the design-level questions their existing tooling cannot: "What does my actual attack surface look like as a graph, not a list?" and "If I could fix one thing this sprint, what would have the highest risk-reduction leverage across all current attack paths?"

**Secondary: Cloud Security Engineer**
A Cloud Security Engineer uses CERIP to go beyond per-resource posture checks: "Which of these 200 over-permissioned IAM roles are actually reachable from the internet, and which sit in fully isolated environments where the permission doesn't matter?"

**Secondary: DevSecOps Engineer**
A DevSecOps Engineer comes to CERIP to close the pipeline-to-production gap: "This hardcoded secret in our GitHub Actions workflow — what production resources does it actually reach, and what's the real severity of this finding in the context of our cloud environment?"

**Secondary: Security Engineer**
A Security Engineer uses CERIP for triage and investigation: "An alert fired on this EC2 instance — what attack paths run through it? What role does it have? What can that role reach? What changed in the last 24 hours that touches this asset?"

---

## Core Questions CERIP Answers

These are the questions CERIP exists to answer. Every architectural decision should be evaluated against whether it makes answering these questions faster, more accurate, or more trustworthy.

1. **"What is my highest-risk asset right now?"** — Ranked by the risk formula (Likelihood × Impact × Reachability), not by raw CVSS or arbitrary severity labels.

2. **"Which attack path is exploitable today, not theoretically?"** — Confirmed attack paths require a demonstrated chain in the graph with `confirmed: true` — meaning all hops exist as real relationships discovered in the environment, not hypothesized.

3. **"What changed my risk posture this week?"** — New nodes, new relationships, new attack paths, and risk score deltas surfaced as a diff against the previous scan, not just a current-state snapshot.

4. **"Which pipeline issue creates real production exposure, versus noise?"** — A hardcoded secret that reaches a production database is Critical. A hardcoded secret in a decommissioned repo with no live infrastructure is noise. CERIP computes the difference by tracing the path.

5. **"If I fix this one misconfiguration, how many attack paths does it block?"** — Graph-aware remediation prioritization: show which nodes or relationships appear as hops in the most attack paths, making their remediation highest-leverage.

6. **"Who can reach this sensitive data store, and by what path?"** — Reverse traversal: given a `SensitiveData` node, enumerate all paths that terminate at it, ranked by reachability score.

7. **"Which IAM roles are reachable via privilege escalation from an internet-exposed entry point?"** — Combines AP-01 through AP-05 (IAM privilege escalation patterns) with AP-06 and AP-07 (internet-exposed entry points) to surface the highest-risk identity exposure.

---

## Non-Goals

The following are explicitly out of scope. Each exclusion is a deliberate choice, not an oversight.

**SIEM replacement.** CERIP does not ingest logs, correlate events, or detect anomalies in real time. SIEMs (Splunk, Sentinel, Elastic Security) solve a different problem — event-stream analysis. CERIP solves posture and path analysis. Conflating them would obscure both the architecture and the skills being developed.

**SOAR replacement.** CERIP surfaces findings; it does not automate responses, open tickets, or orchestrate remediation workflows. Adding a playbook engine would introduce operational complexity (idempotency, rollback, blast-radius of automation failures) that has nothing to do with the security graph reasoning CERIP is built to demonstrate.

**Ticketing platform.** Findings are surfaced in the CERIP UI for human review. Integration with Jira, ServiceNow, or PagerDuty is not in scope. The value of CERIP is the intelligence it produces, not the workflow it triggers.

**Multi-tenant SaaS product.** CERIP runs against a single organization's environment (or a lab). Building multi-tenancy — tenant isolation, data partitioning, billing, per-tenant configuration — would require months of infrastructure work that develops no security architecture competency. This project has exactly one "customer": the person building it.

**Billing or subscription system.** This follows directly from the non-SaaS constraint. There is no revenue model, no pricing tier, no usage metering. Building any of these would be pure distraction.

**AI agents.** CERIP's Phase 7 AI component is a RAG advisor — it explains findings and suggests remediations using retrieval over the knowledge base. It does not plan multi-step actions, call external tools autonomously, or take any action in the environment. Agentic AI security tooling is an emerging and currently unstable discipline; the interview-relevant skill here is RAG and AI-augmented reasoning, not agent architecture.

**Fine-tuned ML models.** CERIP uses a general-purpose LLM (API-based) with retrieval augmentation. Training or fine-tuning a model would require labeled data, compute budget, and MLOps infrastructure — none of which develops the target skills (Security Architecture, Cloud Security, DevSecOps) and all of which are adjacent to a different career track entirely.

---

## Why This Project Exists — Career Framing

CERIP is a deliberately structured skill-development instrument, not a commercial product. The "customer" is future-me sitting in a Security Architecture or Cloud Security interview 12–18 months from now, being asked: "Walk me through a complex security system you designed from scratch — how did you decide on the architecture, how did you model risk, how did you handle the graph traversal problem?" Every architectural decision in this project — graph vs. relational, STRIDE + ATT&CK vs. either alone, pattern-based vs. unbounded traversal — is made with two constraints: (1) it must be the *right* technical decision for the problem, and (2) it must develop a specific, demonstrable competency in Security Architecture, Cloud Security, DevSecOps, or Security Engineering. Decisions that are technically neutral but don't develop competency are avoided. Features that would be required in a commercial product but develop no security-relevant skill (billing, multi-tenancy, SOAR integration) are explicitly cut. This document, and every ADR and journal entry that follows, is written for that future reader — not for a generic audience, not for a product launch, but as a permanent record of what was understood, why it was decided, and what it proved.
