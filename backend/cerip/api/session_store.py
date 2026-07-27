"""
In-process session store.

Maps session-id (UUID string from a browser cookie) to a small dict of
user-scoped data.  Thread-safe for the typical single-worker uvicorn dev
setup; replace the backing store with Redis for multi-worker production.

Only the selected provider and credential handle are stored here.
Credentials themselves are stored nowhere — they exist only as a
GCPAuthenticator instance during the lifetime of a discovery job.
"""

from __future__ import annotations

import threading
import uuid
from typing import Any

_lock = threading.Lock()
_store: dict[str, dict[str, Any]] = {}

SESSION_COOKIE = "cerip_sid"
MAX_SESSIONS = 1_000          # simple eviction guard


def new_session() -> str:
    sid = str(uuid.uuid4())
    with _lock:
        if len(_store) >= MAX_SESSIONS:
            # Evict oldest key (insertion-ordered dict)
            oldest = next(iter(_store))
            del _store[oldest]
        _store[sid] = {}
    return sid


def get(sid: str) -> dict[str, Any] | None:
    with _lock:
        return dict(_store[sid]) if sid in _store else None


def set_key(sid: str, key: str, value: Any) -> None:
    with _lock:
        if sid not in _store:
            _store[sid] = {}
        _store[sid][key] = value


def clear(sid: str) -> None:
    with _lock:
        _store.pop(sid, None)
