"""
Application factory. Security posture, in one place:

  * No CORS: the browser only ever talks to the frontend's own origin, which proxies /api here.
  * Every state-changing request must carry `X-Requested-With: predictax` (a header a cross-site form cannot set),
    on top of SameSite=Strict cookies.
  * Errors never carry internals: expected ones show their safe message, the rest are logged with a reference.
  * Browsers never cache responses (the server keeps a short per-user cache of read-only analytics, see
    response_cache.py), and every response carries the standard hardening headers.
"""
from __future__ import annotations

import os
import uuid

from fastapi import FastAPI, Request, Response
from fastapi.responses import JSONResponse

from backend.api import response_cache
from backend.api.routers import (
    admin_accounts,
    admin_audit,
    admin_auth,
    admin_imports,
    auth,
    comparison,
    customers,
    forecasting,
    inventory,
    overview,
    pricing,
    regional,
    sentiment,
    workspace,
)
from backend.core.config import get_settings
from backend.core.errors import AppError, AuthError
from backend.core.log import configure_logging, get_logger
from backend.services import read_scope

_log = get_logger("predictax.api")
_SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}
CSRF_HEADER = "x-requested-with"
CSRF_VALUE = "predictax"


def create_app() -> FastAPI:
    configure_logging()
    settings = get_settings()
    settings.assert_production_ready()

    app = FastAPI(title="PredictaX API", version="1.0.0", docs_url=None if settings.is_production else "/api/docs",
                  redoc_url=None, openapi_url=None if settings.is_production else "/api/openapi.json")

    response_cache.configure(float(os.environ.get("RESPONSE_CACHE_TTL_S", "300")))

    # Registered before `harden` so it sits inside it: a cached answer still gets the hardening headers.
    @app.middleware("http")
    async def cache_reads(request: Request, call_next):
        if not response_cache.enabled():
            return await call_next(request)
        method, path = request.method, request.url.path
        token = response_cache.access_token(request) if response_cache.cacheable_request(method, path) else None
        if token:
            key = response_cache.key_for(request, token)
            hit = response_cache.lookup(key)
            if hit is not None:
                return Response(content=hit.body, status_code=hit.status, headers=dict(hit.headers))
            response = await call_next(request)
            if (response.status_code == 200 and "set-cookie" not in response.headers
                    and response.headers.get("content-type", "").startswith("application/json")):
                body = b"".join([chunk async for chunk in response.body_iterator])
                headers = [(k, v) for k, v in response.headers.items() if k.lower() != "content-length"]
                tenant = getattr(request.state, "tenant_id", None)
                if tenant:
                    response_cache.store(key, tenant, token, 200, headers, body)
                return Response(content=body, status_code=200, headers=dict(headers))
            return response
        response = await call_next(request)
        if response.status_code < 400 and response_cache.invalidates(method, path):
            tenant = getattr(request.state, "tenant_id", None)
            if tenant and not path.startswith("/api/admin/"):
                response_cache.invalidate_tenant(tenant)
            else:
                response_cache.invalidate_all()
        return response

    @app.middleware("http")
    async def harden(request: Request, call_next):
        if request.method not in _SAFE_METHODS and request.headers.get(CSRF_HEADER) != CSRF_VALUE:
            return JSONResponse({"detail": "Missing request header."}, status_code=403)
        response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "same-origin"
        response.headers["X-Frame-Options"] = "DENY"
        return response

    @app.exception_handler(AuthError)
    async def _auth(_: Request, exc: AuthError):
        return JSONResponse({"detail": str(exc)}, status_code=401)

    @app.exception_handler(AppError)
    async def _expected(_: Request, exc: AppError):
        return JSONResponse({"detail": str(exc)}, status_code=400)

    @app.exception_handler(Exception)
    async def _unexpected(_: Request, exc: Exception):
        reference = uuid.uuid4().hex[:8]
        _log.error("Unhandled error [ref=%s]", reference, exc_info=exc)
        return JSONResponse({"detail": "Something went wrong on our side.", "reference": reference}, status_code=500)

    @app.on_event("startup")
    def _warm_database() -> None:
        read_scope.warm_up()

    @app.get("/api/health", include_in_schema=False)
    def health():
        return {"status": "ok"}

    for router in (auth.router, workspace.router, overview.router, regional.router, comparison.router,
                   forecasting.router, customers.router, inventory.router, pricing.router, sentiment.router,
                   admin_auth.router, admin_accounts.router, admin_audit.router, admin_imports.router):
        app.include_router(router, prefix="/api")
    return app


app = create_app()
