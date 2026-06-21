# ADR-004: Threat Modeling Approach — STRIDE + MITRE ATT&CK

## Status
Proposed

## Context

Phase 3 of CERIP builds the Threat Modeling Engine, which reads the security graph (Asset nodes and their relationships), identifies which assets are exposed to which threat categories, and writes `ThreatScenario` nodes with `likelihood` (1–5) and `impact` (1–5) scores. These scores feed directly into the Risk Scoring formula (ADR-002): `Risk = Likelihood × Impact × Reachability`.

The question is: what threat modeling methodology should the engine use? The methodology must satisfy three constraints:
1. **Structurally mappable to the graph schema:** The methodology must produce categorized outputs that can be mapped to Asset nodes via `AFFECTS` relationships and scored on a consistent 1–5 scale.
2. **Grounded in adversary behavior:** The Likelihood score must be defensible as more than an opinion — it needs to be traceable to data about how frequently a technique is used by real attackers.
3. **Interview-relevant:** Security Architects are expected to know STRIDE. Cloud security practitioners are expected to know MITRE ATT&CK Cloud Matrix. Using both develops both competencies.

The two primary methodologies under consideration are:

**STRIDE** (Spoofing, Tampering, Repudiation, Denial of Service, Information Disclosure, Elevation of Privilege): a Microsoft-originated framework that categorizes threats against system components by *type of threat*. STRIDE is applied per-component: for each Asset node, the threat modeler asks "which STRIDE categories apply to this asset?" STRIDE produces a structured threat catalog but does not provide prevalence data — it cannot tell you whether "Elevation of Privilege on a Lambda function" is common or rare.

**MITRE ATT&CK Cloud Matrix**: a knowledge base of adversary tactics, techniques, and procedures (TTPs) observed in real-world attacks against cloud environments. ATT&CK provides named techniques with IDs (e.g., T1548.005 for Abuse Elevation Control Mechanism: Temporary Elevated Cloud Access), sub-technique descriptions, and crucially, *prevalence data* — how frequently techniques appear in reported incidents. ATT&CK does not prescribe how to structure a system threat model; it categorizes observed adversary behavior.

The decision point: neither methodology alone is sufficient. STRIDE without ATT&CK gives you a threat type (Elevation of Privilege) but no prevalence data for Likelihood scoring. ATT&CK without STRIDE gives you a specific technique (T1548.005) but no systematic way to enumerate all applicable threat categories for a given asset type. Together, they complement each other precisely.

## Options Considered

1. **STRIDE alone** — pros: well-understood, systematic, component-by-component structure maps cleanly to graph Asset nodes, produces `stride_category` property on `ThreatScenario` nodes; cons: produces no Likelihood data — every `ThreatScenario` would require subjective Likelihood assignment with no grounding in real-world adversary behavior; cannot answer "is this technique commonly used?" without ATT&CK supplementation

2. **MITRE ATT&CK alone** — pros: grounded in observed adversary behavior, provides Likelihood data (technique prevalence), widely used in cloud security, direct mapping to real-world attack patterns (AP-01 through AP-10 already carry ATT&CK IDs); cons: ATT&CK is a technique catalog, not a threat modeling methodology — it describes what attackers do, not a systematic process for enumerating what threats apply to a given system component; using ATT&CK alone would mean manually mapping each asset type to applicable techniques without a structural framework, producing inconsistent coverage

3. **PASTA (Process for Attack Simulation and Threat Analysis)** — pros: more rigorous than STRIDE, explicitly risk-centric, maps to business objectives; cons: operationally complex for a solo lab project, requires stakeholder input for business impact assessment that doesn't apply in a lab context, significantly higher effort than STRIDE + ATT&CK for comparable coverage, less widely known as an interview topic for security architecture at this seniority level

4. **STRIDE + MITRE ATT&CK (chosen)** — pros: STRIDE provides the *enumeration framework* (what threat categories apply to this asset?); ATT&CK provides the *technique vocabulary and prevalence data* (what is the specific technique? how often is it used?); together they produce `ThreatScenario` nodes with `stride_category` (from STRIDE), `mitre_mapping` (from ATT&CK), and `likelihood` (from ATT&CK technique prevalence) that are grounded, specific, and explainable; the combination is the industry standard for cloud threat modeling and is directly used in published threat models from AWS, OWASP, and major security consultancies

## Decision

The Threat Modeling Engine applies STRIDE to classify the threat type for each `ThreatScenario` node, and MITRE ATT&CK Cloud Matrix to (a) provide the specific technique name and ID (`mitre_mapping` property) and (b) ground the `likelihood` score in technique prevalence data. STRIDE and ATT&CK are complementary, not competing: STRIDE categorizes, ATT&CK specifies and quantifies.

Mapping convention:
- STRIDE **Elevation of Privilege** → ATT&CK Privilege Escalation tactic (e.g., T1548.005 for AP-01)
- STRIDE **Information Disclosure** → ATT&CK Collection or Exfiltration (e.g., T1530 for AP-10)
- STRIDE **Tampering** → ATT&CK Persistence or Defense Evasion (e.g., T1098.003 for AP-02)
- STRIDE **Spoofing** → ATT&CK Credential Access (e.g., T1098.001 for AP-03)

Likelihood values (1–5) are set by ATT&CK technique prevalence:
- 5: Technique appears frequently in reported cloud incidents (e.g., T1552.005 IMDS abuse, T1530 public bucket exfiltration)
- 4: Technique appears in multiple documented incidents or is actively exploited by known threat actors
- 3: Technique is documented and used in the wild but less frequently observed in cloud environments
- 2: Technique is theoretically viable and has published PoC but limited observed real-world use
- 1: Technique requires significant attacker capability or rarely observed conditions

## Consequences

### This enables:
- Structured, auditable Threat Scenario generation: every `ThreatScenario` node carries both a STRIDE category (for structural classification) and an ATT&CK mapping (for grounding and Likelihood)
- Likelihood scores that are defensible with external evidence ("this is Likelihood 5 because T1552.005 — IMDS abuse for credential access — is documented in multiple public breach reports including Capital One, and appears in MITRE ATT&CK as a commonly observed technique")
- Interview demonstration of both STRIDE (threat modeling methodology) and ATT&CK (adversary behavior knowledge) simultaneously
- Foundation for future improvements: ATT&CK's MITRE-maintained prevalence data can be used to automatically update Likelihood scores as the threat landscape evolves

### This makes harder:
- ATT&CK technique IDs shift between versions (ATT&CK is updated quarterly); CERIP's `mitre_mapping` properties must be validated against the current ATT&CK Cloud Matrix version and updated when techniques are renamed or re-ID'd
- Likelihood assignment is still partially subjective — ATT&CK provides qualitative prevalence signals ("commonly used by threat actors") that the Threat Modeling Engine must translate to a 1–5 scale; this translation requires documented calibration to be consistent

### This explicitly forecloses (for now):
- **Automated ATT&CK prevalence scoring:** In v1, Likelihood values are assigned in the Pattern Library (Appendix B) and encoded in the Threat Modeling Engine's pattern mappings. Automated real-time scoring against ATT&CK's current dataset is a future enhancement.
- **DREAD, PASTA, or other methodologies:** CERIP v1 uses STRIDE + ATT&CK exclusively. Adding additional frameworks would not improve coverage in proportion to the added complexity.

## Skill Developed

Practical threat modeling: the ability to apply STRIDE systematically to cloud asset types, map threats to specific ATT&CK techniques, and produce threat scenarios with defensible Likelihood scores — and to explain, in an interview, why these two frameworks are more powerful in combination than either alone.

## Interview Angle

"How did you approach threat modeling in CERIP — what methodology did you use, and how did you get from a threat category to an actual risk score?"
