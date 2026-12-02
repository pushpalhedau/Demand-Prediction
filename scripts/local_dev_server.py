"""
LOCAL-ONLY API server with the customer login bypassed, so the dashboard can be viewed against the local Docker database.

    python scripts/local_run.py -- python scripts/local_dev_server.py        # serves http://127.0.0.1:8000

Never deploy this. It changes no application code: it imports the real FastAPI app and overrides only the customer
authentication dependency, signing every request in as a demo user of the `localdemo` tenant. It refuses to start unless
the database is on this machine, and `local_run.py` has already pointed auth at a dead address.
"""
from __future__ import annotations

import sys
from collections.abc import AsyncIterator
from urllib.parse import urlparse

import uvicorn
from fastapi import Request

from backend.api import deps
from backend.api.app import app
from backend.auth.client import Identity
from backend.core.config import get_settings
from backend.core.request_context import TenantProfile, bind_request, clear_request
from backend.db.connection import get_admin_session
from backend.db.models import Tenant

SLUG = "localdemo"


def _guard() -> None:
    s = get_settings()
    for url in (s.database_url, s.admin_database_url):
        if urlparse(url).hostname not in ("127.0.0.1", "localhost"):
            sys.exit("REFUSING: local_dev_server only runs against a local database.")


def _tenant() -> tuple:
    db = get_admin_session()
    try:
        t = db.query(Tenant).filter(Tenant.slug == SLUG).first()
        if t is None:
            sys.exit(f"No tenant {SLUG!r} in the local database. Create it and load data first.")
        return t.id, t.name, dict(t.config or {})
    finally:
        db.close()


def main() -> None:
    _guard()
    tenant_id, name, config = _tenant()
    profile = TenantProfile.from_config(tenant_id, name, config)
    who = Identity(user_id="local-demo-user", email="demo@example.com", tenant_id=tenant_id, role="tenant_admin")

    async def local_customer(request: Request) -> AsyncIterator[deps.Caller]:
        lang = request.headers.get("x-lang", "")
        language = lang if lang in deps.SUPPORTED_LANGUAGES else profile.language
        bind_request(profile, language)
        try:
            yield deps.Caller(who, profile, language)
        finally:
            clear_request()

    app.dependency_overrides[deps.customer] = local_customer
    print("[local_dev_server] LOGIN BYPASSED for the local demo tenant. Local use only.")
    uvicorn.run(app, host="127.0.0.1", port=8000, log_level="warning")


if __name__ == "__main__":
    main()
