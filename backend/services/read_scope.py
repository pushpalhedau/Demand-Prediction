"""Let one GET request's database reads share a single connection (see backend/db/request_scope.py for why)."""
from __future__ import annotations

import os

from backend.db import request_scope
from backend.db.connection import get_engine, start_keepalive

__all__ = ["close", "enabled", "forget", "open", "warm_up"]


def enabled() -> bool:
    """On by default; DB_SHARE_REQUEST_CONNECTION=0 switches it off."""
    return os.environ.get("DB_SHARE_REQUEST_CONNECTION", "1") != "0"


def open():  # noqa: A001 - reads naturally as read_scope.open()
    """Start sharing for the current request. Call only for read-only requests, from the request's own task."""
    return request_scope.open_scope(get_engine())


def close(handle) -> None:
    """End the shared transaction and return the connection. Blocking (one round trip): run it in a worker thread."""
    handle.close()


def forget() -> None:
    """Drop the request's scope variable (same context as open())."""
    request_scope.forget_scope()


def warm_up() -> None:
    """Open a database connection now and keep the pool warm, so the first request after a quiet spell is not slow."""
    start_keepalive()
