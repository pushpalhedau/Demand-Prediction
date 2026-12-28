"""
The short-lived response cache: a repeat read is answered from memory, never across users, never past the session's
own expiry, and any write by the tenant makes the next read go back to the database.
No database or auth server needed: the sign-in check and the service behind the route are replaced.
"""
import time
import types
import uuid

import jwt
import pytest
from fastapi.testclient import TestClient

from backend.api import cookies, response_cache
from backend.api.app import app
from backend.services import identity, workspace

SECRET = "test-secret-at-least-32-bytes-long-xxxxxxxx"
CSRF = {"X-Requested-With": "predictax"}
TENANT_A, TENANT_B = uuid.uuid4(), uuid.uuid4()


def _token(tenant: uuid.UUID, ttl: int = 600) -> str:
    return jwt.encode({"sub": "u", "tenant": str(tenant), "exp": int(time.time()) + ttl}, SECRET, algorithm="HS256")


@pytest.fixture(autouse=True)
def _clean(monkeypatch):
    response_cache.invalidate_all()
    response_cache.configure(300)

    def whoami(token):
        tenant = uuid.UUID(jwt.decode(token, SECRET, algorithms=["HS256"])["tenant"])
        return types.SimpleNamespace(identity=types.SimpleNamespace(tenant_id=tenant, email="a@b.c", role="tenant_admin"),
                                     tenant_name="Acme", tenant_config={})
    monkeypatch.setattr(identity, "customer_from_access_token", whoami)
    yield
    response_cache.invalidate_all()


@pytest.fixture
def calls(monkeypatch):
    seen = []

    def filter_options():
        seen.append(1)
        return {"regions": ["R"]}
    monkeypatch.setattr(workspace, "filter_options", filter_options)
    return seen


def _client(token: str) -> TestClient:
    client = TestClient(app)
    client.cookies.set(cookies.ACCESS_COOKIE, token)
    return client


def test_a_repeat_read_is_served_from_memory(calls):
    client = _client(_token(TENANT_A))
    first, second = client.get("/api/workspace/filters"), client.get("/api/workspace/filters")
    assert first.status_code == second.status_code == 200 and first.json() == second.json() == {"regions": ["R"]}
    assert len(calls) == 1
    assert second.headers["cache-control"] == "no-store"       # browsers still never keep it


def test_another_user_never_gets_someone_elses_cached_answer(calls):
    _client(_token(TENANT_A)).get("/api/workspace/filters")
    _client(_token(TENANT_B)).get("/api/workspace/filters")
    assert len(calls) == 2


def test_a_different_query_or_language_is_a_different_answer(calls):
    client = _client(_token(TENANT_A))
    client.get("/api/workspace/filters")
    client.get("/api/workspace/filters", headers={"x-lang": "de"})
    assert len(calls) == 2


def test_a_write_by_the_tenant_drops_its_cached_reads(calls):
    from backend.api.deps import CurrentCustomer

    def write(caller: CurrentCustomer):
        return {"ok": True}
    app.add_api_route("/api/_t/write", write, methods=["POST"])
    client = _client(_token(TENANT_A))
    other = _client(_token(TENANT_B))
    client.get("/api/workspace/filters")
    other.get("/api/workspace/filters")
    assert len(calls) == 2
    assert client.post("/api/_t/write", headers=CSRF).status_code == 200
    client.get("/api/workspace/filters")        # the writer's entry is gone: back to the service
    other.get("/api/workspace/filters")          # the other tenant's entry stays
    assert len(calls) == 3


def test_other_tenants_keep_their_entries_when_one_tenant_writes(calls):
    _client(_token(TENANT_B)).get("/api/workspace/filters")
    response_cache.invalidate_tenant(str(TENANT_A))
    _client(_token(TENANT_B)).get("/api/workspace/filters")
    assert len(calls) == 1


def test_an_expired_session_is_never_answered_from_memory():
    token = _token(TENANT_A, ttl=30)
    key = ("k", "/api/workspace/filters", "", "")
    response_cache.store(key, str(TENANT_A), token, 200, [("content-type", "application/json")], b"{}")
    assert response_cache.lookup(key) is not None
    assert response_cache.lookup(key, now_wall=time.time() + 31) is None


def test_entries_expire_after_the_ttl():
    token = _token(TENANT_A)
    key = ("k", "/p", "", "")
    response_cache.configure(0.05)
    response_cache.store(key, str(TENANT_A), token, 200, [], b"{}")
    time.sleep(0.1)
    assert response_cache.lookup(key) is None


def test_only_read_only_analytics_paths_are_cacheable():
    ok = response_cache.cacheable_request
    assert ok("GET", "/api/overview/glance") and ok("GET", "/api/workspace/filters")
    assert not ok("GET", "/api/me") and not ok("GET", "/api/pricing/refresh-status")
    assert not ok("GET", "/api/sentiment/overview") and not ok("GET", "/api/admin/accounts")
    assert not ok("POST", "/api/overview/glance")


def test_which_writes_invalidate():
    inv = response_cache.invalidates
    assert inv("POST", "/api/pricing/refresh") and inv("POST", "/api/admin/imports") and inv("DELETE", "/api/x")
    assert not inv("GET", "/api/overview/glance")
    assert not inv("POST", "/api/forecasting/report") and not inv("POST", "/api/customers/score-lead")


def test_the_cache_is_bounded(monkeypatch):
    monkeypatch.setattr(response_cache, "MAX_ENTRIES", 3)
    token = _token(TENANT_A)
    for i in range(6):
        response_cache.store(("k", f"/p{i}", "", ""), str(TENANT_A), token, 200, [], b"{}")
    assert len(response_cache._store) == 3
    assert response_cache.lookup(("k", "/p0", "", "")) is None and response_cache.lookup(("k", "/p5", "", "")) is not None


def test_an_oversized_answer_is_not_kept(monkeypatch):
    monkeypatch.setattr(response_cache, "MAX_ENTRY_BYTES", 10)
    response_cache.store(("k", "/p", "", ""), str(TENANT_A), _token(TENANT_A), 200, [], b"x" * 11)
    assert response_cache.lookup(("k", "/p", "", "")) is None
