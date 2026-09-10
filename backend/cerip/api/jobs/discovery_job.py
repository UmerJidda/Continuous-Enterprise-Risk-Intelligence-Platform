"""
In-process discovery job registry.

A DiscoveryJob runs the full GCPDiscoveryService pipeline on a background
thread.  The HTMX polling endpoint reads JobStatus from the registry to
render live progress without WebSockets.

Architecture notes
──────────────────
- One job per session at a time.  Starting a second job for the same session
  replaces the previous one in the registry (old thread keeps running to
  completion but its status is orphaned).
- The on_stage callback is called from the worker thread; it only writes to
  a threading.Lock-protected dict, so it is safe.
- Database session is opened *inside* the worker thread so it is never shared
  with the FastAPI request thread.
- Credentials (GCPAuthenticator) are passed by value into the thread; the
  session store never holds them after the job starts.
"""

from __future__ import annotations

import os
import threading
import time
import uuid
from dataclasses import dataclass, field
from enum import Enum
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from cerip.discovery.gcp.auth import GCPAuthenticator

# All known pipeline stages in display order
STAGES = [
    "Authenticating",
    "Discovering Compute",
    "Discovering Storage",
    "Discovering Databases",
    "Discovering Networking",
    "Discovering IAM",
    "Discovering Kubernetes",
    "Discovering Load Balancers",
    "Persisting Assets",
    "Recording History",
    "Completing Discovery",
]


class JobState(str, Enum):
    PENDING   = "pending"
    RUNNING   = "running"
    COMPLETED = "completed"
    FAILED    = "failed"


@dataclass
class JobStatus:
    job_id:           str
    state:            JobState       = JobState.PENDING
    current_stage:    str            = "Authenticating"
    stage_index:      int            = 0
    assets_found:     int            = 0
    assets_created:   int            = 0
    assets_updated:   int            = 0
    elapsed_seconds:  float          = 0.0
    log:              list[str]      = field(default_factory=list)
    error:            str | None     = None
    run_id:           str | None     = None
    stage_timestamps: dict[str, float] = field(default_factory=dict)

    @property
    def progress_pct(self) -> int:
        return min(100, int((self.stage_index / max(len(STAGES), 1)) * 100))


_lock = threading.Lock()
_jobs: dict[str, JobStatus] = {}          # job_id → status
_session_jobs: dict[str, str] = {}        # session_id → job_id


def start_job(
    session_id: str,
    project_id: str,
    authenticator: "GCPAuthenticator",
) -> str:
    """Start a discovery job and return its job_id."""
    job_id = str(uuid.uuid4())
    status = JobStatus(job_id=job_id, state=JobState.RUNNING)

    with _lock:
        _jobs[job_id] = status
        _session_jobs[session_id] = job_id

    t = threading.Thread(
        target=_run_job,
        args=(job_id, session_id, project_id, authenticator),
        daemon=True,
        name=f"discovery-{job_id[:8]}",
    )
    t.start()
    return job_id


def get_status(job_id: str) -> JobStatus | None:
    with _lock:
        s = _jobs.get(job_id)
        if s is None:
            return None
        # Return a shallow copy so callers can't mutate shared state
        return JobStatus(
            job_id            = s.job_id,
            state             = s.state,
            current_stage     = s.current_stage,
            stage_index       = s.stage_index,
            assets_found      = s.assets_found,
            assets_created    = s.assets_created,
            assets_updated    = s.assets_updated,
            elapsed_seconds   = s.elapsed_seconds,
            log               = list(s.log),
            error             = s.error,
            run_id            = s.run_id,
            stage_timestamps  = dict(s.stage_timestamps),
        )


def job_for_session(session_id: str) -> str | None:
    with _lock:
        return _session_jobs.get(session_id)


# ---------------------------------------------------------------------------
# Worker
# ---------------------------------------------------------------------------

def _update(job_id: str, **kwargs) -> None:
    with _lock:
        status = _jobs.get(job_id)
        if status is None:
            return
        for k, v in kwargs.items():
            setattr(status, k, v)


def _append_log(job_id: str, msg: str) -> None:
    with _lock:
        status = _jobs.get(job_id)
        if status:
            status.log.append(msg)


def _run_job(
    job_id: str,
    session_id: str,
    project_id: str,
    authenticator: "GCPAuthenticator",
) -> None:
    start = time.monotonic()

    def _tick() -> None:
        _update(job_id, elapsed_seconds=round(time.monotonic() - start, 1))

    def on_stage(stage: str, n: int = 0) -> None:
        idx = STAGES.index(stage) if stage in STAGES else 1
        elapsed = round(time.monotonic() - start, 1)
        _update(
            job_id,
            current_stage=stage,
            stage_index=idx,
            assets_found=n,
            elapsed_seconds=elapsed,
        )
        with _lock:
            s = _jobs.get(job_id)
            if s:
                s.stage_timestamps[stage] = elapsed
        _append_log(job_id, f"[{elapsed:.1f}s] {stage}")

    try:
        db_url = os.environ.get("DATABASE_URL", "")
        if not db_url:
            raise RuntimeError("DATABASE_URL is not set")

        from sqlalchemy import create_engine
        from sqlalchemy.orm import sessionmaker

        from cerip.bootstrap import build_inventory_service
        from cerip.discovery.gcp.service import GCPDiscoveryService

        _append_log(job_id, "[0.0s] Authenticating")
        _update(job_id, current_stage="Authenticating", stage_index=0)
        with _lock:
            s = _jobs.get(job_id)
            if s:
                s.stage_timestamps["Authenticating"] = 0.0
        _tick()

        engine = create_engine(db_url, pool_pre_ping=True)
        Session = sessionmaker(bind=engine, autocommit=False, autoflush=False)
        db = Session()

        try:
            inventory_svc = build_inventory_service(db)
            discovery_svc = GCPDiscoveryService.for_full_run(inventory_svc)

            result = discovery_svc.run_full(
                project_id=project_id,
                authenticator=authenticator,
                on_stage=on_stage,
            )

            db.commit()

            # Optional graph projection — skipped if NEO4J_URI is not configured
            try:
                from cerip.graph.infrastructure.neo4j.neo4j_client import (
                    get_neo4j_driver,
                    is_neo4j_configured,
                )
                if is_neo4j_configured() and result.success:
                    from cerip.graph.application.services.graph_projection_service import (
                        GraphProjectionService,
                    )
                    from cerip.graph.infrastructure.neo4j.neo4j_repository import (
                        Neo4jGraphRepository,
                    )
                    elapsed = round(time.monotonic() - start, 1)
                    _append_log(job_id, f"[{elapsed:.1f}s] Projecting graph")
                    graph_repo = Neo4jGraphRepository(get_neo4j_driver())
                    proj_svc = GraphProjectionService(
                        graph_repo=graph_repo,
                        asset_repo=build_inventory_service(db)._assets,
                    )
                    proj = proj_svc.project_account(
                        account_id=project_id,
                        run_id=str(result.run.id) if result.run else None,
                    )
                    _append_log(
                        job_id,
                        f"  Graph: {proj.nodes_created} created, "
                        f"{proj.nodes_updated} updated, "
                        f"{proj.relationships_upserted} rels",
                    )
            except Exception as graph_exc:  # noqa: BLE001
                _append_log(job_id, f"  ⚠ Graph projection skipped: {graph_exc}")

        finally:
            db.close()

        _tick()
        _update(
            job_id,
            state          = JobState.COMPLETED if result.success else JobState.FAILED,
            current_stage  = "Completed" if result.success else "Failed",
            stage_index    = len(STAGES),
            assets_found   = result.assets_discovered,
            assets_created = result.assets_created,
            assets_updated = result.assets_updated,
            elapsed_seconds= round(time.monotonic() - start, 1),
            run_id         = str(result.run.id),
            error          = "; ".join(result.errors) if result.errors else None,
        )
        if result.errors:
            for e in result.errors:
                _append_log(job_id, f"  ⚠ {e}")
        _append_log(
            job_id,
            f"[{round(time.monotonic() - start, 1):.1f}s] "
            f"Done — {result.assets_discovered} discovered, "
            f"{result.assets_created} created, "
            f"{result.assets_updated} updated",
        )

    except Exception as exc:  # noqa: BLE001
        _update(
            job_id,
            state          = JobState.FAILED,
            current_stage  = "Failed",
            error          = str(exc),
            elapsed_seconds= round(time.monotonic() - start, 1),
        )
        _append_log(job_id, f"[ERROR] {exc}")
