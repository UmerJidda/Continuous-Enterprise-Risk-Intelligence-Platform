# CERIP — Continuous Enterprise Risk Intelligence Platform

CERIP answers a single question in real time: **"What is my highest-risk attack path right now, and what changed since yesterday?"**

It is a graph-first security intelligence platform that models cloud assets, IAM identities, CI/CD pipelines, and data stores as a connected knowledge graph, then scores every multi-hop chain from internet-accessible entry points to sensitive data using a reachability-aware risk formula. Results surface as a continuously-updated, ranked list of exploitable attack paths — not a list of disconnected findings.

→ Full product definition: [docs/architecture/product-vision.md](docs/architecture/product-vision.md)

---

## Mission

Most enterprise security tools produce a flat list of findings. CERIP produces a **ranked graph of exploitable paths** — ordered by the product of likelihood, impact, and reachability. A single public-facing VM with an overprivileged service account that can reach a Cloud SQL instance is worth more attention than twenty low-severity misconfigurations on isolated systems. CERIP makes that ordering explicit and keeps it current across every discovery run.

---

## Current Release (v0.5.1)

**v0.5.1 — Visual Polish Complete.** Full inventory + discovery stack running behind a polished dark-mode enterprise UI. One-command Docker startup. 218 tests, 94% coverage.

| Capability | Status |
|---|---|
| PostgreSQL asset inventory | ✓ Complete |
| GCP Compute Engine discovery | ✓ Complete |
| Asset identity engine (UUID5 deterministic IDs) | ✓ Complete |
| Asset history tracking | ✓ Complete |
| Background discovery jobs with live progress | ✓ Complete |
| Session-based credential handling (memory-only) | ✓ Complete |
| FastAPI web application (HTMX + Jinja2) | ✓ Complete |
| Docker Compose one-command startup | ✓ Complete |
| Health endpoints (`/health/live`, `/health/ready`) | ✓ Complete |
| Enterprise dark-mode UI (v0.5.1 visual polish) | ✓ Complete |
| Neo4j graph layer | Phase 2 |
| Attack path detection (AP-01–AP-10) | Phase 4 |
| Risk scoring (L × I × R) | Phase 5 |
| AI Advisor (RAG-only) | Phase 7 |

---

## Features

### Implemented

- **Enterprise Asset Inventory** — PostgreSQL-backed store of normalised cloud assets with full history tracking. Every asset carries a deterministic UUID5 identity stable across discovery runs.
- **GCP Compute Engine Discovery** — Discovers all Compute Engine instances across all zones in a GCP project via `instances.aggregatedList` with full pagination. Supports Application Default Credentials and uploaded service account JSON keys.
- **Background Discovery Jobs** — Discovery runs on a daemon thread with a 6-stage progress pipeline. The UI polls via HTMX every 2 seconds and auto-redirects on completion.
- **Session-Based Credential Handling** — Service account keys are held in process memory only for the duration of the discovery job. Nothing is written to disk, a database, or any external service.
- **FastAPI Backend** — Hexagonal architecture. `InventoryService` never sees SQLAlchemy; route handlers never access private service attributes. Dependency inversion enforced by architecture boundary tests.
- **HTMX Web UI** — No JavaScript framework. Interactive live search, filter, and pagination on the assets table via HTMX fragments. Live discovery progress via polling partials.
- **Asset Explorer** — Full-page asset list with live search across name/native_id, provider filter, type filter, and pagination. Asset detail page shows metadata, security signals (public IP exposure, state), and full change history.
- **Dashboard** — Inventory summary tiles, recent assets table, recent discovery runs panel, asset breakdown by type.
- **Discovery Run History** — All discovery runs stored with status, timing, asset counts, and per-stage timestamps.
- **Docker Deployment** — Multi-stage Dockerfile (builder + non-root runtime). `docker compose up` is the only command required. Entrypoint waits for PostgreSQL (60s timeout), runs Alembic migrations automatically, then starts uvicorn.
- **Health Endpoints** — `/health/live` (liveness, always 200) and `/health/ready` (readiness, real `SELECT 1` + InventoryService construction, 503 on failure). Forward-compatible with Kubernetes probes.
- **Enterprise Design System** — CSS custom properties token layer. Inter typeface. Gradient buttons, layered card shadows, frosted-glass topbar, animated discovery progress, dot-grid background texture.

### Planned (Phase 2–5)

- **Neo4j Graph Layer** — Asset relationship projection from PostgreSQL into Neo4j. All traversal, reachability, and path queries run in Cypher.
- **Attack Path Detection** — 10 locked patterns (AP-01 through AP-10). Detection queries in Cypher. The AP-06 query is 7 lines; the equivalent PostgreSQL recursive CTE is 80.
- **STRIDE Threat Modeling** — ThreatScenario instances per asset type, linked to ThreatLibraryEntry templates via `INSTANCE_OF`.
- **Risk Scoring** — `Likelihood × Impact × Reachability / 25`. Confirmed `AttackPath` instances outrank unconfirmed `ThreatScenario`s in risk correlation (ADR-007).
- **RiskFinding Lifecycle** — Five states: `OPEN`, `ACCEPTED`, `MITIGATED`, `FALSE_POSITIVE`, `EXPIRED`. Status-conflict detection when a mitigated finding's underlying path is still active.

### Future (Phase 6–7)

- **AWS Discovery** — EC2, S3, IAM roles, RDS, Lambda.
- **Microsoft Azure Discovery** — VMs, Storage, Entra ID.
- **Kubernetes Discovery** — Workloads, namespaces, RBAC.
- **AI Advisor** — RAG-only. No agents, no fine-tuning, no autonomous remediation (ADR-008).
- **React Frontend** — Phase 6+ replacement for the current Jinja2 server-rendered UI.
- **Terraform Lab** — AWS reference lab environment (deferred after Phase 2).

---

## Architecture

```
Browser (HTMX + Alpine.js)
        │
        ▼
 FastAPI Application
  ├── Page routes      (cerip/api/web/pages.py)
  ├── Onboarding routes (cerip/api/web/onboarding.py)
  ├── Health endpoints  (cerip/api/health.py)
  └── Session store     (cerip/api/session_store.py)
        │
        ├── Background discovery jobs (cerip/api/jobs/discovery_job.py)
        │           │
        │           ▼
        │   GCP Discovery Engine
        │    ├── GCPAuthenticator    (ADC / service account JSON)
        │    ├── ComputeInstanceCollector (aggregatedList + pagination)
        │    ├── ComputeInstanceNormalizer
        │    └── GCPDiscoveryService (orchestration + on_stage callback)
        │           │
        │           ▼
        ├── InventoryService (cerip/inventory/service.py)
        │    └── AssetIdentityEngine (UUID5 deterministic IDs)
        │           │
        │           ▼
        └── PostgreSQL (via SQLAlchemy + psycopg2)
             ├── assets
             ├── asset_history
             └── discovery_runs

─────────────────── Phase 2 ────────────────────

 InventoryService ──→ Neo4j Graph Engine
                       ├── Asset nodes (derived projection from PostgreSQL)
                       ├── Relationship edges (CONNECTS_TO, HAS_ROLE, etc.)
                       ├── AttackPattern templates (AP-01–AP-10, written once)
                       └── AttackPath / ThreatScenario / RiskFinding instances
```

**Architectural boundaries** (enforced by tests in `cerip/tests/architecture/`):
- `inventory/` and `models/` cannot import `google.*` or `sqlalchemy`
- `discovery/` cannot import `cerip.persistence` directly — must go through `InventoryService`

**Data authority** (ADR-009): PostgreSQL is authoritative for raw discovery payloads. Neo4j (Phase 2) will be authoritative for relationships, findings, and all graph traversal. Neo4j asset properties are derived projections; PostgreSQL is the source of truth.

---

## Quick Start

**Prerequisites:** Docker and Docker Compose.

```bash
git clone <repo-url>
cd CERIP
cp .env.example .env
docker compose up --build
```

Open **http://localhost:8000** — CERIP Explorer is ready.

No manual database setup, no Alembic commands, no `export DATABASE_URL`. The compose stack handles everything.

### What happens on `docker compose up`

```
postgres  | database system is ready to accept connections

backend   | ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
backend   |   CERIP Explorer
backend   |
backend   |   Environment : development
backend   |   Database    : postgres
backend   | ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
backend   |
backend   |   Postgres    : Waiting (timeout: 60s)...
backend   |   Postgres    : Ready (1s)
backend   |   Migration   : Running...
backend   | INFO  [alembic.runtime.migration] Running upgrade -> 0001_initial_schema
backend   |   Migration   : Complete
backend   |   API         : Starting...
backend   |   Listening   : http://0.0.0.0:8000
backend   | ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
backend   |
backend   | INFO:     Application startup complete.
backend   | INFO:     Uvicorn running on http://0.0.0.0:8000 (Press CTRL+C to quit)
```

### Common operations

```bash
# Stop the stack
docker compose down

# Stop and delete all data (reset to a clean slate)
docker compose down -v

# Rebuild after a dependency change (requirements.txt / Dockerfile)
docker compose build --no-cache && docker compose up

# Follow logs for a specific service
docker compose logs -f backend
docker compose logs -f postgres

# Open a shell in the backend container
docker compose exec backend sh

# Run tests (against the running database)
docker compose exec backend python -m pytest

# Run tests with coverage
docker compose exec backend python -m pytest --cov=cerip
```

### Hot reload during development

```bash
cp docker-compose.override.yml.example docker-compose.override.yml
# Edit docker-compose.override.yml — the backend volume mount is pre-configured
docker compose up
```

With the override active, any change to `backend/cerip/` takes effect immediately without a container rebuild.

### Running discovery from the CLI

```bash
# Application Default Credentials (gcloud auth application-default login):
docker compose exec backend python -m cerip discover gcp --project-id my-gcp-project

# Service account key mounted into the container:
docker compose exec -e GOOGLE_APPLICATION_CREDENTIALS=/tmp/key.json backend \
    python -m cerip discover gcp --project-id my-gcp-project
```

Or use the web UI at **http://localhost:8000/setup** — drag-and-drop the JSON key file and click Start Discovery.

### Health endpoints

| Endpoint | Purpose | Response |
|---|---|---|
| `GET /health/live` | Liveness — process is running | `200 {"status": "alive"}` |
| `GET /health/ready` | Readiness — PostgreSQL + InventoryService healthy | `200 {"status": "ready", "checks": {...}}` |
| `GET /health/ready` | Readiness — dependency failure | `503 {"status": "unavailable", "checks": {...}}` |

`/health/ready` executes a real `SELECT 1` against PostgreSQL and constructs `InventoryService` to verify the full dependency chain. Used by the Docker Compose `healthcheck` on the backend service and forward-compatible with Kubernetes probes.

### Running tests locally (without Docker)

```bash
cd backend
export DATABASE_URL=postgresql+psycopg2://cerip:cerip@localhost:5432/cerip
python -m pytest                    # 218 tests
python -m pytest --cov=cerip        # with coverage (94%)
```

---

## Product Walkthrough

*Screenshots will be added once the UI stabilises. The placeholders below map to actual routes in the application.*

### Welcome Screen

![Welcome Screen](docs/images/welcome.png)

The entry point after `docker compose up`. Displays the platform mission, a one-click CTA to start discovery, and a live phase status panel showing what is built and what is planned.

### Dashboard

![Dashboard](docs/images/dashboard.png)

Inventory summary tiles (total assets, compute, storage, IAM, Cloud SQL, other), recent assets table, recent discovery runs panel, and asset breakdown by type. Updates on every page load.

### Assets

![Assets](docs/images/assets.png)

Full inventory table with live HTMX search across asset name and native ID, provider filter, asset type filter, and paginated results. Columns: name, provider, type, state, project/account, region/zone, public IP exposure, last seen.

### Asset Detail

![Asset Detail](docs/images/asset_detail.png)

Per-asset detail page. Security signals (public IP exposure, operational state), full metadata, and a complete change history log showing every field that changed between discovery runs.

### Discovery Runs

![Discovery Runs](docs/images/discovery_runs.png)

History of all discovery runs with status badge, provider, timing, and asset count. Click any run for the full detail view including per-stage timestamps.

### Provider Selection

![Provider Selection](docs/images/setup.png)

Multi-cloud provider selector. GCP is available; AWS, Azure, and Kubernetes show as planned. Selection routes to the credential configuration screen.

### Credential Upload

![Credential Upload](docs/images/connect.png)

File-upload-first credential flow. Drag-and-drop a GCP service account JSON key — the project ID is auto-extracted from the file. Application Default Credentials available as a secondary tab. Credentials never leave process memory.

### Discovery Progress

![Discovery Progress](docs/images/discovery_progress.png)

Live 6-stage progress tracker with animated shimmer progress bar, per-stage timestamps, asset counts, and a scrolling discovery log. HTMX-polled every 2 seconds. Auto-redirects to dashboard on completion.

### Settings

![Settings](docs/images/settings.png)

Platform settings page. Currently shows session and configuration options.

---

## Screenshots

### Dashboard

![Dashboard](docs/images/dashboard.png)

Inventory summary with stat tiles, recent assets, and discovery run history.

### Assets Table

![Assets](docs/images/assets.png)

Live-filtered asset inventory with provider, type, state, and public IP exposure columns.

### Discovery Progress

![Discovery Progress](docs/images/discovery_progress.png)

6-stage animated progress tracker with per-stage timing and live log output.

### Credential Upload

![Credential Upload](docs/images/connect.png)

Drag-and-drop service account key upload with auto-extracted project ID.

---

## Repository Structure

```
CERIP/
├── backend/
│   └── cerip/
│       ├── api/
│       │   ├── app.py                  # FastAPI factory — mounts routers, init_db
│       │   ├── health.py               # /health/live and /health/ready endpoints
│       │   ├── server.py               # ASGI entry point for uvicorn
│       │   ├── session_store.py        # Thread-safe in-process session store
│       │   ├── templates_registry.py   # Jinja2 singleton (breaks circular import)
│       │   ├── jobs/
│       │   │   └── discovery_job.py    # Background job registry + JobStatus
│       │   ├── web/
│       │   │   ├── pages.py            # 10 page routes + HTMX fragments
│       │   │   └── onboarding.py       # Provider → credentials → discovery launch
│       │   ├── templates/
│       │   │   ├── base.html           # App shell: sidebar, topbar, footer
│       │   │   ├── components/         # 11 Lucide-compatible SVG icon components
│       │   │   ├── pages/              # 12 full-page templates
│       │   │   └── partials/           # HTMX polling targets (assets, progress)
│       │   └── static/
│       │       └── css/app.css         # Design system: tokens → components
│       ├── bootstrap/                  # build_inventory_service() factory
│       ├── discovery/
│       │   ├── cli.py                  # python -m cerip discover gcp --project-id
│       │   └── gcp/
│       │       ├── auth.py             # GCPAuthenticator (ADC + service account)
│       │       ├── collector.py        # ComputeInstanceCollector (aggregatedList)
│       │       ├── normalizer.py       # ComputeInstanceNormalizer → AssetCreate
│       │       └── service.py          # GCPDiscoveryService (on_stage callback)
│       ├── inventory/
│       │   ├── ports.py                # Protocol contracts (runtime_checkable)
│       │   └── service.py              # InventoryService — no SQLAlchemy visible
│       ├── models/                     # Pure domain models (no DB dependencies)
│       │   ├── asset.py
│       │   ├── discovery.py
│       │   └── enums.py
│       ├── persistence/
│       │   ├── database.py             # SQLAlchemy engine + session factory
│       │   ├── orm.py                  # ORM models (assets, history, runs)
│       │   └── repositories.py         # PostgresAssetRepository
│       ├── validation/
│       │   └── identity.py             # generate_asset_id() — UUID5 stable IDs
│       └── tests/
│           ├── architecture/           # Boundary tests: no google.* in inventory
│           ├── discovery/              # GCP auth, collector, normalizer, service
│           ├── integration/            # Real DB: domain mapping, atomicity
│           └── unit/                   # InventoryService unit + fake invariants
├── docs/
│   ├── adr/                            # ADR-001 through ADR-009 (locked decisions)
│   ├── architecture/                   # Product vision, high-level arch, graph schema
│   ├── attack-paths/                   # AP-01 through AP-10 detection specs
│   ├── risk-scoring/                   # Risk formula v1 specification
│   └── threat-models/                  # STRIDE + ATT&CK per asset type (Phase 3)
├── journal/
│   └── phase-0/                        # First-person reasoning entries
├── Dockerfile                          # Multi-stage: builder + non-root runtime
├── docker-compose.yml                  # postgres:16 + backend; neo4j/redis placeholders
├── docker-compose.override.yml.example # Hot-reload mount for development
├── entrypoint.sh                       # pg_isready wait → alembic → uvicorn
├── .env.example                        # Required env vars with generation hints
├── frontend/                           # Reserved — Phase 6+
├── terraform/                          # Reserved — Phase 0.5 (after Phase 2)
├── scripts/                            # Reserved
└── tests/                              # Reserved for future integration tests
```

---

## Architectural Decisions

All locked decisions require an ADR amendment before any code change challenges them. Full rationale in [docs/adr/](docs/adr/).

| ID | Decision |
|---|---|
| ADR-001 | Graph-first architecture — Neo4j for all traversal, relationships, and findings |
| ADR-002 | Risk formula: `Likelihood × Impact × Reachability`, max score 25 |
| ADR-003 | Neo4j over Neptune and in-memory alternatives |
| ADR-004 | STRIDE + ATT&CK for threat modeling |
| ADR-005 | Pattern-based attack path detection — 10 locked patterns AP-01 through AP-10 |
| ADR-006 | Soft-delete only — asset nodes carry `deleted_at`, never hard-deleted |
| ADR-007 | Confirmed `AttackPath` instances outrank unconfirmed `ThreatScenario`s in risk correlation |
| ADR-008 | AI Advisor: RAG-only — no agents, no fine-tuning, no autonomous remediation |
| ADR-009 | PostgreSQL authoritative for raw payloads; Neo4j authoritative for relationships + findings |

---

## Roadmap

| Milestone | Focus | Status |
|---|---|---|
| Phase 0 | Architecture documents, ADRs, graph schema, attack path library, risk formula | ✓ Complete |
| Phase 1A | PostgreSQL inventory, InventoryService, dependency inversion, 139 tests | ✓ Complete |
| Phase 1B | GCP Compute Engine discovery pipeline, CLI, 218 tests, 94% coverage | ✓ Complete |
| Phase 1.5 | CERIP Explorer: FastAPI + HTMX web UI, onboarding, live progress, full inventory views | ✓ Complete |
| v0.5.0 | Docker Compose one-command startup, automatic migrations, health endpoints | ✓ Complete |
| v0.5.1 | Enterprise visual polish: design tokens, gradient buttons, card shadows, glass topbar | ✓ Complete |
| Phase 0.5 | Terraform lab environment (AWS) | Deferred — after Phase 2 |
| Phase 2 | Neo4j graph layer: asset relationship projection, Cypher traversal, graph queries | **Next** |
| Phase 3 | STRIDE threat modeling: ThreatScenario instances, ThreatLibraryEntry templates | Planned |
| Phase 4 | Attack path detection: AP-01–AP-10 Cypher queries, AttackPath instances | Planned |
| Phase 5 | Risk scoring: L × I × R / 25, RiskFinding lifecycle, Redis job queue | Planned |
| Phase 6 | Additional discovery sources: AWS, Kubernetes | Planned |
| Phase 7 | AI Advisor: RAG pipeline, no agents, no autonomous remediation | Planned |

---

## Personal Note

**This is a personal skill-development project, not a commercial product.** CERIP is a deliberately structured instrument for compressing 5+ years of Security Architecture, Cloud Security, and DevSecOps experience into 12–18 months of hands-on building. The "customer" is the person building it — specifically, that person sitting in an interview 12–18 months from now and being asked to explain how they designed a complex security system from the ground up.

There is no revenue model, no multi-tenancy, no production deployment. The value is in the understanding built by making every architectural decision intentionally, documenting the reasoning, and being able to defend it under technical interrogation.
