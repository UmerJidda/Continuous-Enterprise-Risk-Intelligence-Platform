# CERIP — Continuous Enterprise Risk Intelligence Platform

CERIP answers a single question in real time: **"What is my highest-risk attack path right now, and what changed since yesterday?"** It is a graph-first security intelligence platform that models cloud assets, IAM identities, CI/CD pipelines, and data stores as a connected knowledge graph, scores every multi-hop chain from internet-accessible entry points to sensitive data using a reachability-aware risk formula, and surfaces the results as a continuously-updated, ranked list of exploitable attack paths — not a list of disconnected findings.

→ Full product definition: [docs/architecture/product-vision.md](docs/architecture/product-vision.md)

---

## Current Phase

**Phase 1.5 — CERIP Explorer (Web UI) — Complete.**

Phase 1A delivered the PostgreSQL asset inventory. Phase 1B added GCP Compute Engine discovery. Phase 1.5 adds the web interface that ties them together — a FastAPI + HTMX + Jinja2 application with a dark-mode design system, multi-cloud onboarding flow, live discovery progress, and the full inventory UI.

**218 tests, 94% coverage.**

### Running the web interface

```bash
cd backend
export DATABASE_URL=postgresql://cerip:cerip@localhost:5432/cerip
python -m cerip serve              # starts on http://localhost:8000
python -m cerip serve --port 9000  # custom port
```

### Running a discovery from the CLI

```bash
cd backend
export DATABASE_URL=postgresql://cerip:cerip@localhost:5432/cerip
# with Application Default Credentials (gcloud auth application-default login):
python -m cerip discover gcp --project-id my-gcp-project
# with a service account key:
export GOOGLE_APPLICATION_CREDENTIALS=/path/to/service-account.json
python -m cerip discover gcp --project-id my-gcp-project
```

### Running tests

```bash
cd backend
python -m pytest                   # all 218 tests
python -m pytest --cov=cerip       # with coverage report
```

---

## What's been built

### Phase 1A — PostgreSQL Asset Inventory

| Component | Location | What it does |
|-----------|----------|--------------|
| `AssetModel` / `DiscoveryRunModel` | `cerip/persistence/models.py` | SQLAlchemy ORM mapped to `assets` and `discovery_runs` tables |
| `PostgresAssetRepository` | `cerip/persistence/repositories.py` | Full CRUD + search + count + GROUP BY type; port contract kept in `inventory/ports.py` |
| `InventoryService` | `cerip/inventory/service.py` | Business logic layer; never sees SQLAlchemy; all dependencies injected as protocols |
| `AssetIdentityEngine` | `cerip/inventory/identity.py` | Deterministic `generate_asset_id()` — stable across runs; provider + type + native_id → UUID5 |
| Asset history tracking | `cerip/persistence/models.py` | `AssetHistoryModel` records every state change with `change_type`, `old_value`, `new_value` |

### Phase 1B — GCP Compute Engine Discovery

| Component | Location | What it does |
|-----------|----------|--------------|
| `GCPAuthenticator` | `cerip/discovery/gcp/auth.py` | ADC + `from_service_account_info()` constructor; wraps failures as `GCPAuthenticationError` |
| `ComputeInstanceCollector` | `cerip/discovery/gcp/collector.py` | `instances.aggregatedList` across all zones with full pagination |
| `ComputeInstanceNormalizer` | `cerip/discovery/gcp/normalizer.py` | Maps raw GCP fields → `AssetCreate`; extracts public IP, state, tags, zone |
| `GCPDiscoveryService` | `cerip/discovery/gcp/service.py` | Orchestrates run lifecycle; accepts `on_stage` callback for live progress reporting |
| CLI | `cerip/discovery/cli.py` | `python -m cerip discover gcp --project-id PROJECT_ID` |

### Phase 1.5 — CERIP Explorer (Web UI)

| Component | Location | What it does |
|-----------|----------|--------------|
| FastAPI app factory | `cerip/api/app.py` | `create_app()` mounts static files, includes routers, calls `init_db()` on startup |
| Page routes | `cerip/api/web/pages.py` | 10 page handlers + 1 HTMX fragment; all use `InventoryService` public methods only |
| Onboarding routes | `cerip/api/web/onboarding.py` | Provider selection → credential config → discovery launch → live progress |
| Session store | `cerip/api/session_store.py` | Thread-safe in-process `{sid: dict}` store; designed as Redis drop-in |
| Discovery job registry | `cerip/api/jobs/discovery_job.py` | Background daemon thread per job; `JobStatus` with per-stage timestamps; HTMX-polled |
| Templates registry | `cerip/api/templates_registry.py` | Jinja2 singleton isolated in its own module to break circular import |
| Design system | `cerip/api/static/css/app.css` | Dark-mode CSS custom properties; sidebar, topbar, stat cards, data tables, badges |
| Base shell | `cerip/api/templates/base.html` | Sidebar + topbar (with session-aware connection label) + content + footer |

**Onboarding flow:** drag-and-drop GCP service account JSON key → auto-extracts project ID → validate connection → start discovery → live 6-stage progress page (HTMX-polled every 2 s) → auto-redirect to dashboard on completion. Credentials never touch disk — memory-only for the lifetime of the job thread.

Architectural boundaries enforced by tests in `cerip/tests/architecture/`:
- `inventory/` and `models/` cannot import `google.*` or `sqlalchemy`
- `discovery/` cannot import `cerip.persistence` directly (must go through `InventoryService`)

---

## Repository Structure

```
cerip/
├── docs/
│   ├── architecture/      # Product vision, high-level architecture, graph schema
│   ├── adr/               # Architecture Decision Records (ADR-001 through ADR-009)
│   ├── threat-models/     # STRIDE + ATT&CK threat models per asset type (Phase 3)
│   ├── attack-paths/      # Attack path library: AP-01 through AP-10
│   ├── risk-scoring/      # Risk formula specification and worked examples
│   └── interviews/        # Interview prep materials
├── journal/
│   └── phase-0/           # First-person reasoning journal: decisions, tradeoffs, surprises
├── backend/
│   └── cerip/
│       ├── api/           # FastAPI app, templates, static, session store, job registry
│       ├── discovery/     # GCP discovery pipeline (collector, normalizer, service, CLI)
│       ├── inventory/     # InventoryService, ports (protocol contracts), identity engine
│       ├── persistence/   # SQLAlchemy models, PostgreSQL repositories, bootstrap
│       └── tests/         # 218 tests — unit, integration, architecture boundary checks
├── frontend/              # Reserved for Phase 6+
├── terraform/             # Reserved for Phase 0.5 (deferred after Phase 2)
└── lab/                   # Reserved for Phase 0.5
```

---

## Architectural Decisions (Locked)

All locked decisions require an ADR amendment before any code change challenges them.

| ID | Decision |
|----|----------|
| ADR-001 | Graph-first architecture — Neo4j for all traversal, relationships, and findings |
| ADR-002 | Risk formula: `Likelihood × Impact × Reachability`, max score 25 |
| ADR-003 | Neo4j over Neptune and in-memory alternatives |
| ADR-004 | STRIDE + ATT&CK for threat modeling |
| ADR-005 | Pattern-based attack path detection — 10 locked patterns AP-01 through AP-10 |
| ADR-006 | Soft-delete only — asset nodes carry `deleted_at`, never hard-deleted |
| ADR-007 | Confirmed `AttackPath` instances outrank unconfirmed `ThreatScenario`s in risk correlation |
| ADR-008 | AI Advisor: RAG-only — no agents, no fine-tuning, no autonomous remediation |
| ADR-009 | PostgreSQL authoritative for raw payloads; Neo4j authoritative for relationships + findings |

Full rationale in [docs/adr/](docs/adr/).

---

## Roadmap

| Phase | Focus | Status |
|-------|-------|--------|
| 0 | Architecture documents, ADRs, schema, attack path library | ✓ Complete |
| 1A | PostgreSQL inventory, InventoryService, dependency inversion | ✓ Complete |
| 1B | GCP Compute Engine discovery pipeline, CLI | ✓ Complete |
| 1.5 | CERIP Explorer web UI, onboarding, live progress, inventory views | ✓ Complete |
| 0.5 | Terraform lab (AWS) | Deferred — after Phase 2 |
| 2 | Neo4j graph layer, asset relationship projection | Next |
| 3 | STRIDE threat modeling, ThreatScenario instances | Planned |
| 4 | Attack path detection (AP-01–AP-10 Cypher queries) | Planned |
| 5 | Risk scoring: L × I × R / 25, RiskFinding lifecycle | Planned |
| 6 | Additional discovery sources (AWS, Kubernetes) | Planned |
| 7 | AI Advisor (RAG, no agents) | Planned |

---

## Personal Note

**This is a personal skill-development project, not a commercial product.** CERIP is a deliberately structured instrument for compressing 5+ years of Security Architecture, Cloud Security, and DevSecOps experience into 12–18 months of hands-on building. The "customer" is the person building it — specifically, that person sitting in an interview 12–18 months from now and being asked to explain how they designed a complex security system from the ground up.

There is no revenue model, no multi-tenancy, no production deployment. The value is in the understanding built by making every architectural decision intentionally, documenting the reasoning, and being able to defend it under technical interrogation.
