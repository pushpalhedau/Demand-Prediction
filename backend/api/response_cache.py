"""
Short-lived cache of finished analytics responses, in this process.

Why: every dashboard tab fans out into many queries against a database that is a continental round trip away,
so a repeat visit (switching tabs and back, a refresh) cost as much as the first. A finished JSON answer for
the same signed-in user, URL, filters and language does not change within minutes unless data is written.

Safety rules, each one deliberate:
  * Only GETs on an explicit allow-list of read-only analytics paths, and only 200 JSON answers that set no cookie.
  * The key holds the caller's own access token, so one user can never be served another user's answer. The token's
    own expiry is checked on every hit, so an expired session is never answered from here (it falls through to the
    real auth check and gets its 401).
  * Each entry remembers its tenant. Any write by that tenant (and any admin-console write, for every tenant)
    drops its entries, so an import, a pricing refresh or a retrain shows on the next load.
  * Bounded by entry count and bytes: this runs on a small server.
  * RESPONSE_CACHE_TTL_S=0 turns it off.
"""
from __future__ import annotations

import base64
import json
import threading
import time
from collections import OrderedDict

from backend.api import cookies

_ALLOWED_PREFIXES = (
    "/api/overview/", "/api/comparison/", "/api/regional/", "/api/inventory/", "/api/customers/",
    "/api/pricing/overview", "/api/pricing/plan", "/api/pricing/detail", "/api/forecasting/options",
    "/api/workspace/filters", "/api/workspace/cities",
)
# POSTs that only compute an answer and write nothing a cached read could show.
_READ_ONLY_POSTS = ("/api/forecasting/report", "/api/customers/score-lead", "/api/sentiment/briefing",
                    "/api/sentiment/forecast-check", "/api/auth/")

MAX_ENTRIES = 300
MAX_BYTES = 40 * 1024 * 1024
MAX_ENTRY_BYTES = 4 * 1024 * 1024


class _Entry:
    __slots__ = ("stored_at", "tenant", "expires_at", "status", "headers", "body")

    def __init__(self, tenant: str, expires_at: float, status: int, headers: list[tuple[str, str]], body: bytes):
        self.stored_at = time.monotonic()
        self.tenant = tenant
        self.expires_at = expires_at
        self.status = status
        self.headers = headers
        self.body = body


_lock = threading.Lock()
_store: OrderedDict[tuple[str, str, str, str], _Entry] = OrderedDict()
_bytes = 0


def cacheable_request(method: str, path: str) -> bool:
    return method == "GET" and path.startswith(_ALLOWED_PREFIXES)


def invalidates(method: str, path: str) -> bool:
    """A successful write that could change what a cached read shows."""
    if method in ("GET", "HEAD", "OPTIONS"):
        return False
    return not path.startswith(_READ_ONLY_POSTS)


def token_expiry(token: str) -> float | None:
    """The `exp` claim of a JWT as epoch seconds, read without verifying (the token was verified when stored)."""
    try:
        payload = token.split(".")[1]
        data = json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))
        return float(data["exp"])
    except Exception:  # noqa: BLE001 - any malformed token simply means "do not cache"
        return None


def key_for(request, token: str) -> tuple[str, str, str, str]:
    return token, request.url.path, request.url.query, request.headers.get("x-lang", "")


def lookup(key: tuple[str, str, str, str], now_wall: float | None = None) -> _Entry | None:
    now = time.monotonic()
    wall = now_wall if now_wall is not None else time.time()
    with _lock:
        entry = _store.get(key)
        if entry is None:
            return None
        if now >= entry.stored_at + _ttl or wall >= entry.expires_at:
            _drop(key)
            return None
        _store.move_to_end(key)
        return entry


_ttl = 300.0


def configure(ttl_seconds: float) -> None:
    global _ttl
    _ttl = float(ttl_seconds)


def enabled() -> bool:
    return _ttl > 0


def store(key: tuple[str, str, str, str], tenant: str, token: str, status: int, headers: list[tuple[str, str]],
          body: bytes) -> None:
    global _bytes
    exp = token_expiry(token)
    if exp is None or len(body) > MAX_ENTRY_BYTES:
        return
    entry = _Entry(tenant, exp, status, headers, body)
    with _lock:
        if key in _store:
            _drop(key)
        _store[key] = entry
        _bytes += len(body)
        while _store and (len(_store) > MAX_ENTRIES or _bytes > MAX_BYTES):
            _drop(next(iter(_store)))


def _drop(key) -> None:
    global _bytes
    entry = _store.pop(key, None)
    if entry is not None:
        _bytes -= len(entry.body)


def invalidate_tenant(tenant: str) -> None:
    with _lock:
        for key in [k for k, e in _store.items() if e.tenant == tenant]:
            _drop(key)


def invalidate_all() -> None:
    global _bytes
    with _lock:
        _store.clear()
        _bytes = 0


def access_token(request) -> str | None:
    return cookies.access_token(request)
