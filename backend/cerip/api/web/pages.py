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

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import HTMLResponse

from cerip.api import session_store
from cerip.api.templates_registry import get_templates
from cerip.api.web.deps import InventoryServiceDep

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
def discovery_search(request: Request):
    return get_templates().TemplateResponse(
        request, "pages/discovery.html", _ctx(page_title="Search", connection_label=_connection_label(request))
    )


# ---------------------------------------------------------------------------
# Dashboard
# ---------------------------------------------------------------------------

@router.get("/dashboard")
def dashboard(request: Request, svc: InventoryServiceDep):
    counts_by_type = svc.count_assets_by_type()
    total          = sum(counts_by_type.values())
    runs           = svc.list_runs(limit=6)
    recent_assets  = svc.list_assets(limit=8)
    last_run       = runs[0] if runs else None

    # Bucket counts for the summary tiles
    compute_types = {"ec2_instance", "lambda_function", "gce_instance"}
    storage_types = {"s3_bucket", "cloud_storage_bucket"}
    iam_types     = {"iam_user", "iam_role", "iam_policy", "gcp_service_account"}
    db_types      = {"rds_instance"}

    compute = sum(v for k, v in counts_by_type.items() if k in compute_types)
    storage = sum(v for k, v in counts_by_type.items() if k in storage_types)
    iam     = sum(v for k, v in counts_by_type.items() if k in iam_types)
    db      = sum(v for k, v in counts_by_type.items() if k in db_types)
    other   = total - compute - storage - iam - db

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
            other=other,
            counts_by_type=counts_by_type,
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
        ),
    )


@router.get("/partials/assets", response_class=HTMLResponse)
def assets_partial(
    request: Request,
    svc: InventoryServiceDep,
    q: str | None = Query(default=None),
    provider: str | None = Query(default=None),
    asset_type: str | None = Query(default=None),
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


# ---------------------------------------------------------------------------
# Settings
# ---------------------------------------------------------------------------

@router.get("/settings")
def settings(request: Request):
    return get_templates().TemplateResponse(
        request, "pages/settings.html", _ctx(page_title="Settings", connection_label=_connection_label(request))
    )
