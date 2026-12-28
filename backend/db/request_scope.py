"""
One database connection (and one transaction) shared by every read query of a single GET request.

Why: the database is far from the API server, so each round trip costs ~150 ms. Without sharing, every
repository call checked out its own pooled connection and paid for a pre-ping, the tenant `set_config` at BEGIN and
the rollback on return, around four round trips per query. Sharing pays that once per request.

Only read-only GET requests open a scope (see `backend.api.deps.customer`). Anything that writes, runs for a long
time between queries (Postgres aborts a transaction idle for 60 s) or hands work to a background thread must keep
using ordinary per-call sessions. Code outside a scope is unaffected.
"""
from __future__ import annotations

from contextvars import ContextVar

from sqlalchemy.engine import Connection, Engine


class SharedConnection:
    """A lazily opened connection plus its transaction. The tenant is pinned when the transaction begins."""

    def __init__(self, engine: Engine):
        self._engine = engine
        self._conn: Connection | None = None
        self._tx = None
        self.closed = False

    def connection(self) -> Connection:
        if self._conn is None:
            self._conn = self._engine.connect()
            self._tx = self._conn.begin()          # fires the engine's "begin" hook: one set_config for the request
        return self._conn

    def close(self) -> None:
        self.closed = True
        try:
            if self._tx is not None and self._tx.is_active:
                self._tx.rollback()
        finally:
            if self._conn is not None:
                self._conn.close()
                self._conn = None


_current: ContextVar[SharedConnection | None] = ContextVar("px_shared_connection", default=None)


def open_scope(engine: Engine) -> SharedConnection:
    """Start a scope in the CURRENT context (call it from the request's own task, not a worker thread)."""
    shared = SharedConnection(engine)
    _current.set(shared)
    return shared


def forget_scope() -> None:
    """Clear the scope variable. Same context as open_scope; close() itself may run in a worker thread."""
    _current.set(None)


def current() -> SharedConnection | None:
    """The request's shared connection, or None (no scope, or the request has finished)."""
    shared = _current.get()
    return shared if shared is not None and not shared.closed else None
