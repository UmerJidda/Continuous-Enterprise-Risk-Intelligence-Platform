# ADR-008: AI Advisor Design Constraints — RAG-Only, No Agents, No Fine-Tuning

## Status
Proposed

## Context

Phase 7 adds an AI Advisor component. The question is not whether to add AI — the answer is yes, because AI-augmented security reasoning is a relevant and demonstrable skill for senior security roles. The question is *what kind of AI system* to build, and more importantly, *what not to build*.

This ADR exists primarily to prevent scope creep. The Phase 7 component is the easiest place in the project to overengineer: AI systems have many appealing extensions (agents that can take actions, fine-tuned models for security-specific classification, multi-step reasoning chains, autonomous remediation workflows). Each extension is technically interesting and would consume months of work that develops AI engineering skills rather than security architecture skills. The purpose of this project is the latter.

The Phase 7 scope lock: **RAG (Retrieval-Augmented Generation) over the CERIP knowledge base + live graph context, for the specific purpose of explaining findings and suggesting remediations in natural language.** Nothing beyond this.

**What RAG means here:** When a Security Architect views a `RiskFinding` in the UI and clicks "Explain this finding," the AI Advisor:
1. Retrieves relevant documents from `docs/attack-paths/` (the AP-0X files for the matched pattern), `docs/threat-models/` (the threat model for the affected asset), and any matching entries in `docs/risk-scoring/`
2. Fetches the live graph context for the specific finding: the nodes and relationships that form the matched attack path, the `contributing_factors[]` from the `RiskFinding` node, the asset properties (public_ip, privileged, classification, etc.)
3. Sends the retrieved context + a structured prompt to a Claude API call (no fine-tuning, standard API)
4. Returns the explanation and suggested remediations to the UI

This is straightforward RAG. It is not an agent. It does not take any action.

## Options Considered

1. **Agentic AI (autonomous multi-step reasoning with tool use)** — pros: more impressive demo, can answer complex multi-hop questions by iteratively querying the graph; cons: agentic AI security tooling is an emerging and currently unstable discipline with significant risks (prompt injection in graph data, autonomous actions with unintended side effects, unclear accountability when an agent makes a mistake); the learning objective here is *understanding RAG and AI-augmented security reasoning*, not *building an agentic system*; agentic AI is a different career competency than security architecture, and adding it would dilute the project's focus; rejected

2. **Fine-tuned model** — pros: could produce a security-domain-specialized LLM that answers attack-path questions better than a general model; cons: requires labeled training data (thousands of high-quality (question, answer) pairs on security topics — not feasible for a solo project), compute budget (fine-tuning runs require GPU time), MLOps infrastructure (model hosting, versioning, evaluation pipelines), and develops ML engineering skills rather than security architecture skills; the existing Anthropic/Claude models already have extensive security domain knowledge that RAG can supplement without fine-tuning; rejected

3. **No AI component** — pros: reduces scope, eliminates dependency on external AI API; cons: misses a real and relevant competency (AI-augmented security reasoning is a frequent interview topic and a real direction for the field); rejected

4. **RAG over CERIP knowledge base + live graph context (chosen)** — pros: directly develops the skills of designing a RAG system (chunking strategy, retrieval, prompt engineering, context injection), integrating live structured data (graph) with unstructured documents (attack path docs), and explaining complex security findings in natural language; is implementable in a single Phase without infrastructure investment; uses the CERIP knowledge base that was already built in Phase 0–5 as the retrieval corpus, so no additional data collection is required; the resulting AI advisor can genuinely explain AP-06's chain, suggest specific remediations (remove public IP from instance, restrict role permissions, add vpc endpoint), and reference the specific properties from the matched attack path

## Decision

Phase 7 implements a RAG-only AI Advisor with the following explicit constraints:

**In scope:**
- Retrieval from `docs/attack-paths/`, `docs/threat-models/`, `docs/risk-scoring/` (the CERIP knowledge base)
- Live graph context injection: the specific nodes, properties, and relationships of the finding being explained
- API-based LLM call (Claude via Anthropic API; standard API, no fine-tuning)
- Natural language explanation of a finding + suggested remediations returned to the UI
- Explanation of *why* the risk score is what it is, in terms of the contributing factors

**Explicitly out of scope (scope lock, not "maybe later"):**
- **No agents:** The AI Advisor does not call tools, query the database autonomously, or take multi-step reasoning actions. One retrieval step, one LLM call, one response. If the answer requires multiple graph queries, the UI fetches that context before the LLM call — the LLM never has its own tool access.
- **No fine-tuning:** Standard Claude API, standard model. No model training, no LoRA, no quantized models, no model hosting.
- **No autonomous remediation:** The AI Advisor suggests remediations in text; it never executes them, never modifies IAM policies, never creates pull requests, never calls cloud APIs. The word "suggest" is load-bearing.
- **No persistent memory / conversation history beyond a single finding session:** Each "Explain this finding" session is stateless. The advisor does not remember previous sessions or build a model of the user over time.

**Why these constraints are the right call, not limitations:**
The learning objective for Phase 7 is: *understand how to augment a security platform with AI explanation capabilities using RAG*. That objective is fully met by the in-scope design. The out-of-scope items — agents, fine-tuning, autonomous remediation — are different, larger, and in the case of autonomous remediation, genuinely risky in a security context. A system that autonomously modifies IAM policies "suggested by AI" based on a graph traversal result requires an entirely different risk management framework. That is a product design problem, not a security architecture skill.

## Consequences

### This enables:
- Natural language explanation of attack paths and risk scores (the #1 user request for AI in security tools: "explain this finding to me")
- Demonstrable RAG system design in a security context: retrieval strategy, chunking of attack path documents, prompt engineering for security explanations
- API-based AI integration skill (Anthropic SDK, structured prompt design, context window management)
- Phase 7 can be completed in a bounded time period because the scope is precisely defined

### This makes harder:
- Explaining findings that require real-time graph traversal beyond the pre-fetched context: the UI must fetch the relevant graph context before the LLM call; the LLM cannot "go get more data" if the initial context is insufficient
- Handling follow-up questions in a conversation: since each session is stateless, a user who asks "but what about this other path?" starts a new context window without memory of the previous explanation

### This explicitly forecloses (for now):
- **Agentic AI security tooling:** No tool-calling, no autonomous graph traversal, no multi-step reasoning chains. If this is added later, it requires a new ADR with a threat model for the agentic attack surface (prompt injection, tool misuse, unintended remediation side effects).
- **Fine-tuned security model:** Not in scope at any phase. If CERIP were a commercial product, a fine-tuned model might be worth the investment. For a skill-development project, it is not.
- **Autonomous remediation:** Never. The product's value is in intelligence, not in taking autonomous actions in production environments. Any future version of CERIP that takes autonomous actions requires a fundamentally different risk and accountability model.

## Skill Developed

RAG system design for security: retrieval strategy over structured and unstructured security knowledge, context injection from a live graph into an LLM prompt, and prompt engineering for precise, grounded security explanations — all without building an agentic system that introduces risks disproportionate to the learning value.

## Interview Angle

"How did you design the AI component in CERIP — what does it do, what does it explicitly not do, and why did you draw those boundaries?"
