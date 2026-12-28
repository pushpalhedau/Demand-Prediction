from sqlalchemy import create_engine, event
from sqlalchemy.orm import declarative_base, sessionmaker

from backend.core.config import get_settings
from backend.core.request_context import current_tenant_id

Base = declarative_base()

_settings = get_settings()
_settings.assert_production_ready()


def _build_engine(url: str):
    return create_engine(
        url,
        pool_pre_ping=True,
        pool_size=_settings.db_pool_size,
        max_overflow=_settings.db_max_overflow,
        pool_recycle=1800,
        connect_args={
            # Without this, a stalled TCP handshake or a connection pooler that never grants a slot hangs the
            # driver indefinitely instead of raising. 10s is generous for any reachable Postgres (local or hosted).
            "connect_timeout": 10,
            # If a client dies mid-transaction (killed process, dropped connection) before COMMIT/ROLLBACK, Postgres
            # otherwise leaves that transaction open indefinitely, holding whatever locks it acquired and silently
            # blocking every later query that touches the same rows. A hosted database's own role often cannot
            # terminate other sessions (no superuser), so the only recovery was restarting the whole database.
            # This makes Postgres abort any transaction that sits idle for 60s on its own, instead.
            "options": "-c idle_in_transaction_session_timeout=60000",
        },
    )


# App engine: restricted role, row-level security enforced.
_app_engine = _build_engine(_settings.database_url)
# Admin engine: table owner. Migrations and tenant provisioning ONLY.
_admin_engine = _build_engine(_settings.admin_database_url)

# Kept so `from database.connection import engine` in scripts still resolves.
engine = _app_engine


@event.listens_for(_app_engine, "begin")
def _bind_tenant_to_transaction(conn):
    """
    Pin the transaction to the active tenant. set_config(..., true) is
    transaction-local, so it is safe with pooled/PgBouncer connections: it can
    never leak to the next borrower of the same physical connection.
    """
    tid = current_tenant_id()
    if tid is not None:
        conn.exec_driver_sql("SELECT set_config('app.current_tenant_id', %s, true)", (str(tid),))


_AppSession = sessionmaker(autocommit=False, autoflush=False, bind=_app_engine)
_AdminSession = sessionmaker(autocommit=False, autoflush=False, bind=_admin_engine)


def get_engine():
    """Tenant-scoped engine (RLS enforced). Use for pd.read_sql and raw SQL."""
    return _app_engine


def get_admin_engine():
    return _admin_engine


def get_db_session():
    """Tenant-scoped session. The tenant comes from tenant_context() or the logged-in Streamlit session."""
    from backend.db import request_scope
    shared = request_scope.current()
    if shared is not None:
        # Inside a read-only GET request: join the request's one connection/transaction instead of checking out a
        # new one. rollback_only means this session's commit()/close() never end the shared transaction.
        return _AppSession(bind=shared.connection(), join_transaction_mode="rollback_only")
    return _AppSession()


def get_admin_session():
    """Owner session for provisioning. Bypasses RLS on `tenants`; still subject to it on data tables."""
    return _AdminSession()


def init_all_tables():
    """Create all tables and (re)apply row-level security (idempotent). Runs as the table owner."""
    import backend.db.models  # noqa: F401
    from backend.db.rls import apply_rls, resync_sequences
    Base.metadata.create_all(_admin_engine)
    apply_rls(_admin_engine)
    resync_sequences(_admin_engine)
