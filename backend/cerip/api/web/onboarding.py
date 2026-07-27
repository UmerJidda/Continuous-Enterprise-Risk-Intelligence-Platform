"""
Onboarding flow routes — provider selection, credential config, discovery launch.

POST /onboarding/select-provider   store provider choice in session
POST /onboarding/validate-gcp      validate service-account JSON + project ID
POST /onboarding/start-discovery   launch background job, redirect to /discovery/{job_id}
GET  /discovery/{job_id}           live progress page
GET  /discovery/{job_id}/poll      HTMX polling fragment (partial HTML)
"""

from __future__ import annotations

import json

from fastapi import APIRouter, File, Form, Request, UploadFile
from fastapi.responses import HTMLResponse, RedirectResponse, Response

from cerip.api import session_store
from cerip.api.jobs import discovery_job
from cerip.api.templates_registry import get_templates


def _connection_label(request: Request) -> str | None:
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

router = APIRouter()


def _sid(request: Request) -> str:
    """Return existing session ID or create one."""
    sid = request.cookies.get(session_store.SESSION_COOKIE)
    if not sid or session_store.get(sid) is None:
        sid = session_store.new_session()
    return sid


def _ctx(**kwargs) -> dict:
    return kwargs


# ---------------------------------------------------------------------------
# Step 1 – Provider selection
# ---------------------------------------------------------------------------

@router.post("/onboarding/select-provider", response_class=HTMLResponse)
async def select_provider(request: Request, provider: str = Form(...)):
    sid = _sid(request)
    session_store.set_key(sid, "provider", provider)

    response = RedirectResponse(url=f"/connect?provider={provider}", status_code=303)
    response.set_cookie(
        session_store.SESSION_COOKIE,
        sid,
        httponly=True,
        samesite="lax",
        max_age=3600,
    )
    return response


# ---------------------------------------------------------------------------
# Step 2 – Credential validation
# ---------------------------------------------------------------------------

@router.post("/onboarding/validate-gcp", response_class=HTMLResponse)
async def validate_gcp(
    request: Request,
    project_id: str = Form(...),
    credential_mode: str = Form("adc"),
    service_account_json: str = Form(""),
    service_account_file: UploadFile | None = File(default=None),
):
    sid = _sid(request)

    # If a file was uploaded, read it and use it as the SA JSON
    if service_account_file and service_account_file.filename:
        raw_bytes = await service_account_file.read()
        service_account_json = raw_bytes.decode("utf-8", errors="replace")
        credential_mode = "service_account"

    # Resolve auth — service account JSON (from file or paste) or ADC
    auth_error: str | None = None
    detected_project_id: str | None = None
    try:
        from cerip.discovery.gcp.auth import GCPAuthenticator, GCPAuthenticationError

        if credential_mode == "service_account" and service_account_json.strip():
            try:
                info = json.loads(service_account_json)
                # Auto-extract project_id if not provided
                if not project_id.strip() and info.get("project_id"):
                    detected_project_id = info["project_id"]
                    project_id = detected_project_id
            except json.JSONDecodeError as exc:
                auth_error = f"Invalid JSON: {exc}"
                info = None

            if info is not None:
                try:
                    authenticator = GCPAuthenticator.from_service_account_info(info)
                except GCPAuthenticationError as exc:
                    auth_error = str(exc)
                    authenticator = None
        else:
            try:
                authenticator = GCPAuthenticator()
            except GCPAuthenticationError as exc:
                auth_error = str(exc)
                authenticator = None

    except Exception as exc:  # noqa: BLE001
        auth_error = str(exc)
        authenticator = None

    if auth_error or authenticator is None:
        html = get_templates().TemplateResponse(
            request,
            "partials/credential_status.html",
            _ctx(
                ok=False,
                message=auth_error or "Authentication failed",
                project_id=project_id,
                credential_mode=credential_mode,
            ),
        )
        response = Response(content=html.body, media_type="text/html")
        response.set_cookie(session_store.SESSION_COOKIE, sid, httponly=True, samesite="lax", max_age=3600)
        return response

    # Stash authenticator in session under a job-specific key
    # (not persisted to disk; lives only in the process memory dict)
    handle = str(id(authenticator))
    session_store.set_key(sid, "authenticator_handle", handle)
    session_store.set_key(sid, f"auth_{handle}", authenticator)
    session_store.set_key(sid, "project_id", project_id)
    session_store.set_key(sid, "credential_mode", credential_mode)

    html = get_templates().TemplateResponse(
        request,
        "partials/credential_status.html",
        _ctx(
            ok=True,
            message="Connection verified",
            project_id=project_id,
            credential_mode=credential_mode,
            handle=handle,
        ),
    )
    response = Response(content=html.body, media_type="text/html")
    response.set_cookie(session_store.SESSION_COOKIE, sid, httponly=True, samesite="lax", max_age=3600)
    return response


# ---------------------------------------------------------------------------
# Step 3 – Launch discovery
# ---------------------------------------------------------------------------

@router.post("/onboarding/start-discovery", response_class=HTMLResponse)
async def start_discovery(
    request: Request,
    project_id: str = Form(...),
    handle: str = Form(...),
):
    sid = _sid(request)
    session = session_store.get(sid) or {}

    auth_key = f"auth_{handle}"
    authenticator = session.get(auth_key)

    if authenticator is None:
        return RedirectResponse(url="/connect?error=session_expired", status_code=303)

    job_id = discovery_job.start_job(
        session_id=sid,
        project_id=project_id,
        authenticator=authenticator,
    )

    # Remove authenticator from session — it now lives inside the worker thread
    session_store.set_key(sid, auth_key, None)

    response = RedirectResponse(url=f"/discovery/{job_id}", status_code=303)
    response.set_cookie(session_store.SESSION_COOKIE, sid, httponly=True, samesite="lax", max_age=3600)
    return response


# ---------------------------------------------------------------------------
# Discovery progress page
# ---------------------------------------------------------------------------

@router.get("/discovery/{job_id}", response_class=HTMLResponse)
def discovery_progress(request: Request, job_id: str):
    status = discovery_job.get_status(job_id)
    if status is None:
        return RedirectResponse(url="/discovery-runs", status_code=303)

    return get_templates().TemplateResponse(
        request, "pages/discovery_progress.html", _ctx(page_title="Discovery", connection_label=_connection_label(request), job_id=job_id, status=status),
    )


# ---------------------------------------------------------------------------
# HTMX polling fragment
# ---------------------------------------------------------------------------

@router.get("/discovery/{job_id}/poll", response_class=HTMLResponse)
def discovery_poll(request: Request, job_id: str):
    status = discovery_job.get_status(job_id)
    if status is None:
        return Response(content="<div>Job not found</div>", media_type="text/html")

    return get_templates().TemplateResponse(
        request, "partials/discovery_progress.html", _ctx(job_id=job_id, status=status),
    )
