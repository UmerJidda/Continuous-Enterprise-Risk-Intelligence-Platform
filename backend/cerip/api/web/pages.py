"""
Page route handlers.

Each handler calls InventoryService via public methods only — no private
attribute access.  All business logic stays in the service layer.

Routes
------
GET /                         welcome
GET /setup                    provider selection
GET /connect                  credential config
GET /discovery                search page
GET /dashboard                inventory dashboard
GET /assets                   asset list (with filter, search, pagination)
GET /assets/{asset_id}        asset detail
GET /discovery-runs           run history
GET /discovery-runs/{run_id}  run detail
GET /settings                 application settings

HTMX fragments
--------------
GET /partials/assets          paginated assets table (for live filter/search)
"""

from __future__ import annotations

import uuid
from typing import Any

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import HTMLResponse, RedirectResponse

from cerip.api import session_store
from cerip.api.templates_registry import get_templates
from cerip.api.web.deps import InventoryServiceDep

# Single source of truth: provider → ordered list of (value, display_label) tuples.
# Adding a new provider requires only adding an entry here.
PROVIDER_ASSET_TYPES: dict[str, list[tuple[str, str]]] = {
    "gcp": [
        ("gce_instance",         "GCE Instance"),
        ("cloud_storage_bucket", "GCS Bucket"),
        ("cloud_sql_instance",   "Cloud SQL"),
        ("gcp_vpc_network",      "VPC Network"),
        ("gcp_subnet",           "Subnet"),
        ("gcp_firewall_rule",    "Firewall Rule"),
        ("gcp_static_ip",        "Static IP"),
        ("gcp_service_account",  "Service Account"),
        ("gke_cluster",          "GKE Cluster"),
        ("gcp_load_balancer",    "Load Balancer"),
    ],
    "aws": [
        ("ec2_instance",    "EC2 Instance"),
        ("lambda_function", "Lambda"),
        ("rds_instance",    "RDS Instance"),
        ("s3_bucket",       "S3 Bucket"),
        ("iam_user",        "IAM User"),
        ("iam_role",        "IAM Role"),
        ("iam_policy",      "IAM Policy"),
    ],
    "github": [
        ("github_repo", "GitHub Repo"),
        ("pipeline",    "Pipeline"),
    ],
}


def _asset_types_for_providers(providers: list[str]) -> list[tuple[str, str]]:
    """Return (value, label) pairs for all active providers, deduped, in order."""
    seen: set[str] = set()
    result: list[tuple[str, str]] = []
    for p in providers:
        for val, label in PROVIDER_ASSET_TYPES.get(p, []):
            if val not in seen:
                seen.add(val)
                result.append((val, label))
    return result

router = APIRouter(default_response_class=HTMLResponse)


def _ctx(**kwargs) -> dict:
    return kwargs


def _connection_label(request: Request) -> str | None:
    """Return a topbar label like 'GCP · my-project-123' from the active session."""
    sid = request.cookies.get(session_store.SESSION_COOKIE)
    if not sid:
        return None
    sess = session_store.get(sid)
    if not sess:
        return None
    project_id = sess.get("project_id")
    provider = sess.get("provider", "gcp").upper()
    if project_id:
        return f"{provider} · {project_id}"
    return None


# ---------------------------------------------------------------------------
# Welcome / onboarding entry points
# ---------------------------------------------------------------------------

@router.get("/")
def welcome(request: Request):
    return get_templates().TemplateResponse(
        request, "pages/welcome.html", _ctx(page_title="Welcome", connection_label=_connection_label(request))
    )


@router.get("/setup")
def setup(request: Request):
    return get_templates().TemplateResponse(
        request, "pages/setup.html", _ctx(page_title="Select Provider", connection_label=_connection_label(request))
    )


@router.get("/connect")
def connect(request: Request):
    return get_templates().TemplateResponse(
        request, "pages/connect.html", _ctx(page_title="Configure Credentials", connection_label=_connection_label(request))
    )


@router.get("/discovery")
def discovery_search(request: Request, svc: InventoryServiceDep):
    counts_by_provider = svc.count_assets_by_provider()
    providers_active   = list(counts_by_provider.keys())
    return get_templates().TemplateResponse(
        request, "pages/discovery.html", _ctx(
            page_title="Search",
            connection_label=_connection_label(request),
            providers_active=providers_active,
        )
    )


# ---------------------------------------------------------------------------
# Dashboard
# ---------------------------------------------------------------------------

@router.get("/dashboard")
def dashboard(request: Request, svc: InventoryServiceDep):
    counts_by_type     = svc.count_assets_by_type()
    counts_by_provider = svc.count_assets_by_provider()
    counts_by_region   = svc.count_assets_by_region()
    total              = sum(counts_by_type.values())
    runs               = svc.list_runs(limit=8)
    recent_assets      = svc.list_assets(limit=10)
    last_run           = runs[0] if runs else None
    public_count       = svc.count_public_assets()
    regions            = svc.list_distinct_regions()
    providers_active   = list(counts_by_provider.keys())
    distinct_regions   = len(regions)

    compute_types = {"ec2_instance", "lambda_function", "gce_instance"}
    storage_types = {"s3_bucket", "cloud_storage_bucket"}
    iam_types     = {"iam_user", "iam_role", "iam_policy", "gcp_service_account"}
    db_types      = {"rds_instance", "cloud_sql_instance"}
    network_types = {"gcp_vpc_network", "gcp_subnet", "gcp_firewall_rule", "gcp_static_ip", "gcp_load_balancer"}
    k8s_types     = {"gke_cluster"}

    compute  = sum(v for k, v in counts_by_type.items() if k in compute_types)
    storage  = sum(v for k, v in counts_by_type.items() if k in storage_types)
    iam      = sum(v for k, v in counts_by_type.items() if k in iam_types)
    db       = sum(v for k, v in counts_by_type.items() if k in db_types)
    network  = sum(v for k, v in counts_by_type.items() if k in network_types)
    k8s      = sum(v for k, v in counts_by_type.items() if k in k8s_types)
    other    = total - compute - storage - iam - db - network - k8s

    return get_templates().TemplateResponse(
        request,
        "pages/dashboard.html",
        _ctx(
            page_title="Dashboard",
            connection_label=_connection_label(request),
            total=total,
            compute=compute,
            storage=storage,
            iam=iam,
            db=db,
            network=network,
            k8s=k8s,
            other=other,
            public_count=public_count,
            distinct_regions=distinct_regions,
            providers_active=providers_active,
            counts_by_type=counts_by_type,
            counts_by_provider=counts_by_provider,
            counts_by_region=counts_by_region,
            runs=runs,
            recent_assets=recent_assets,
            last_run=last_run,
        ),
    )


# ---------------------------------------------------------------------------
# Asset inventory
# ---------------------------------------------------------------------------

@router.get("/assets")
def asset_list(
    request: Request,
    svc: InventoryServiceDep,
    q: str | None = Query(default=None),
    provider: str | None = Query(default=None),
    asset_type: str | None = Query(default=None),
    page: int = Query(default=1, ge=1),
):
    per_page = 25
    offset   = (page - 1) * per_page

    counts_by_provider = svc.count_assets_by_provider()
    providers_active   = list(counts_by_provider.keys())
    asset_type_options = _asset_types_for_providers(providers_active)

    if q and q.strip():
        assets = svc.search_assets(q.strip(), limit=per_page + 1, offset=offset)
        total  = None          # search doesn't cheap-count; use None to hide total
    else:
        assets = svc.list_assets(
            provider=provider or None,
            asset_type=asset_type or None,
            limit=per_page + 1,
            offset=offset,
        )
        total = svc.count_assets(provider=provider or None, asset_type=asset_type or None)

    has_next = len(assets) > per_page
    assets   = assets[:per_page]

    return get_templates().TemplateResponse(
        request,
        "pages/assets.html",
        _ctx(
            page_title="Assets",
            connection_label=_connection_label(request),
            assets=assets,
            q=q or "",
            provider_filter=provider or "",
            asset_type_filter=asset_type or "",
            page=page,
            per_page=per_page,
            has_prev=page > 1,
            has_next=has_next,
            total=total,
            providers_active=providers_active,
            asset_type_options=asset_type_options,
        ),
    )


@router.get("/partials/assets", response_class=HTMLResponse)
def assets_partial(
    request: Request,
    svc: InventoryServiceDep,
    q: str | None = Query(default=None),
    provider: str | None = Query(default=None),
    asset_type: str | None = Query(default=None),
    state: str | None = Query(default=None),
    page: int = Query(default=1, ge=1),
):
    per_page = 25
    offset   = (page - 1) * per_page

    if q and q.strip():
        assets = svc.search_assets(q.strip(), limit=per_page + 1, offset=offset)
        total  = None
    else:
        assets = svc.list_assets(
            provider=provider or None,
            asset_type=asset_type or None,
            limit=per_page + 1,
            offset=offset,
        )
        total = svc.count_assets(provider=provider or None, asset_type=asset_type or None)

    has_next = len(assets) > per_page
    assets   = assets[:per_page]

    return get_templates().TemplateResponse(
        request,
        "partials/assets_table.html",
        _ctx(
            assets=assets,
            q=q or "",
            provider_filter=provider or "",
            asset_type_filter=asset_type or "",
            page=page,
            per_page=per_page,
            has_prev=page > 1,
            has_next=has_next,
            total=total,
        ),
    )


@router.get("/assets/{asset_id}")
def asset_detail(request: Request, asset_id: str, svc: InventoryServiceDep):
    asset = svc.get_asset(asset_id)
    if asset is None:
        raise HTTPException(status_code=404, detail="Asset not found")
    history = svc.get_asset_history(asset_id, limit=25)
    return get_templates().TemplateResponse(
        request,
        "pages/asset_detail.html",
        _ctx(
            page_title=asset.name or asset.native_id,
            connection_label=_connection_label(request),
            asset=asset,
            history=history,
        ),
    )


# ---------------------------------------------------------------------------
# Discovery runs
# ---------------------------------------------------------------------------

@router.get("/discovery-runs")
def discovery_runs(request: Request, svc: InventoryServiceDep):
    runs = svc.list_runs(limit=100)
    return get_templates().TemplateResponse(
        request, "pages/discovery_runs.html", _ctx(page_title="Discovery Runs", connection_label=_connection_label(request), runs=runs),
    )


@router.get("/discovery-runs/{run_id}")
def discovery_run_detail(request: Request, run_id: str, svc: InventoryServiceDep):
    try:
        uid = uuid.UUID(run_id)
    except ValueError:
        raise HTTPException(status_code=404, detail="Invalid run ID")
    run = svc.get_run(uid)
    if run is None:
        raise HTTPException(status_code=404, detail="Discovery run not found")
    return get_templates().TemplateResponse(
        request, "pages/discovery_run_detail.html", _ctx(page_title=f"Run {run_id[:8]}…", connection_label=_connection_label(request), run=run),
    )


@router.post("/discovery-runs/{run_id}/delete")
def delete_run(request: Request, run_id: str, svc: InventoryServiceDep):
    try:
        uid = uuid.UUID(run_id)
    except ValueError:
        raise HTTPException(status_code=404, detail="Invalid run ID")
    svc.delete_run(uid)
    return RedirectResponse(url="/discovery-runs", status_code=303)


@router.post("/discovery-runs/delete-all")
def delete_all_runs(request: Request, svc: InventoryServiceDep):
    svc.delete_all_runs()
    return RedirectResponse(url="/discovery-runs", status_code=303)


@router.get("/providers")
def providers(request: Request, svc: InventoryServiceDep):
    counts_by_provider = svc.count_assets_by_provider()
    runs = svc.list_runs(limit=50)
    last_run_by_provider: dict[str, Any] = {}
    for run in runs:
        p = run.provider.value
        if p not in last_run_by_provider:
            last_run_by_provider[p] = run
    return get_templates().TemplateResponse(
        request, "pages/providers.html",
        _ctx(
            page_title="Cloud Providers",
            connection_label=_connection_label(request),
            counts_by_provider=counts_by_provider,
            last_run_by_provider=last_run_by_provider,
        ),
    )


@router.get("/discovery/{job_id}/complete")
def discovery_complete(request: Request, job_id: str):
    from cerip.api.jobs import discovery_job
    status = discovery_job.get_status(job_id)
    if status is None:
        return RedirectResponse(url="/discovery-runs", status_code=303)
    return get_templates().TemplateResponse(
        request, "pages/discovery_complete.html",
        _ctx(
            page_title="Discovery Complete",
            connection_label=_connection_label(request),
            job_id=job_id,
            status=status,
        ),
    )


# ---------------------------------------------------------------------------
# Settings
# ---------------------------------------------------------------------------

@router.get("/settings")
def settings(request: Request):
    return get_templates().TemplateResponse(
        request, "pages/settings.html", _ctx(page_title="Settings", connection_label=_connection_label(request))
    )


# ---------------------------------------------------------------------------
# Graph Explorer
# ---------------------------------------------------------------------------

@router.get("/explorer/graph")
def graph_explorer(request: Request):
    return get_templates().TemplateResponse(
        request, "pages/graph_explorer.html", _ctx(page_title="Infrastructure Graph", connection_label=_connection_label(request))
    )
