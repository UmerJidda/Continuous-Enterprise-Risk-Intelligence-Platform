# CERIP — Continuous Enterprise Risk Intelligence Platform

CERIP answers a single question in real time: **"What is my highest-risk attack path right now, and what changed since yesterday?"** It is a graph-first security intelligence platform that models cloud assets, IAM identities, CI/CD pipelines, and data stores as a connected knowledge graph, scores every multi-hop chain from internet-accessible entry points to sensitive data using a reachability-aware risk formula, and surfaces the results as a continuously-updated, ranked list of exploitable attack paths — not a list of disconnected findings.

→ Full product definition: [docs/architecture/product-vision.md](docs/architecture/product-vision.md)

---

## Repository Structure

```
cerip/
├── docs/
│   ├── architecture/   # Product vision, high-level architecture, graph schema
│   ├── adr/            # Architecture Decision Records (ADR-001 through ADR-008)
│   ├── threat-models/  # STRIDE + ATT&CK threat models per asset type (Phase 3)
│   ├── attack-paths/   # Attack path library: AP-01 through AP-10
│   ├── risk-scoring/   # Risk formula specification and worked examples
│   └── interviews/     # Interview prep materials (Phase 0 output)
├── journal/
│   └── phase-0/        # Security reasoning journal: decisions, assumptions, mistakes, tradeoffs, lessons
├── backend/            # FastAPI, async workers, discovery engines, graph layer, scoring (Phase 1+)
├── frontend/           # React UI (Phase 1+)
├── terraform/          # Infrastructure as code for lab environment (Phase 0.5+)
├── lab/                # Lab setup scripts and configurations (Phase 0.5+)
├── tests/              # Test suites (Phase 1+)
└── scripts/            # Utility scripts (Phase 1+)
```

---

## Personal Note

**This is a personal skill-development project, not a commercial product.** CERIP is a deliberately structured instrument for compressing 5+ years of Security Architecture, Cloud Security, and DevSecOps experience into 12–18 months of hands-on building. The "customer" is the person building it — specifically, that person sitting in an interview 12–18 months from now and being asked to explain how they designed a complex security system from the ground up.

There is no revenue model, no multi-tenancy, no production deployment. The value is in the understanding built by making every architectural decision intentionally, documenting the reasoning, and being able to defend it.

---

## Current Phase

**Phase 0 — Architecture and Documentation.** No production code. All deliverables are Markdown documents. See [docs/architecture/](docs/architecture/) and [docs/adr/](docs/adr/) for the current output.
