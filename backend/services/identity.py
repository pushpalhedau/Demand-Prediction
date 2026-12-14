"""
Sign-in for the two kinds of user, kept strictly apart:

  * customer users belong to exactly one tenant (their login carries a tenant_id claim);
  * operators run the admin console and belong to no tenant.

A token for one kind is refused by the other. The frontend stores the returned session objects and
calls `refresh_*` before they expire; it never handles a token or talks to the auth server itself.
"""
from __future__ import annotations

import time
from dataclasses import dataclass

from backend.auth import client as auth_client
from backend.auth.client import Identity, Operator
from backend.core.errors import AuthError
from backend.core.request_context import tenant_context
from backend.core.security import LoginThrottle, RedisLoginThrottle, make_login_throttle
from backend.db.models import Tenant
from backend.db.session import session_scope
from backend.tenancy import audit

__all__ = ["AuthError", "CustomerSession", "Identity", "Operator", "OperatorSession", "SignedIn", "auth_configured",
           "customer_from_access_token", "forget_tenant", "load_active_tenant", "operator_from_access_token", "refresh_customer",
           "refresh_operator", "sign_in", "sign_in_customer", "sign_in_operator", "tenant_is_active"]


_customer_throttle = make_login_throttle("customer")
_operator_throttle = make_login_throttle("operator")
_login_throttle = make_login_throttle("login")           # the shared sign-in form, where the kind is not known up front


@dataclass(frozen=True)
class CustomerSession:
    identity: Identity
    tenant_name: str
    tenant_config: dict
    refresh_token: str | None
    expires_at: int
    access_token: str | None = None       # set for API sign-ins, which keep it in an httpOnly cookie


@dataclass(frozen=True)
class OperatorSession:
    operator: Operator
    refresh_token: str | None
    expires_at: int
    access_token: str | None = None       # set for API sign-ins, which keep it in an httpOnly cookie


def auth_configured() -> bool:
    return auth_client.is_configured()


def _tenant_config(tenant: Tenant) -> dict:
    """The tenant's settings as the request sees them, with its plan (a column the account cannot write) added."""
    return {**(tenant.config or {}), "plan": "standard" if getattr(tenant, "plan", None) == "standard" else "pro"}


def forget_tenant(tenant_id) -> None:
    """Drop the remembered lookup so a plan or status change shows on the next request, not a minute later."""
    _tenant_seen.pop(tenant_id, None)


def load_active_tenant(tenant_id) -> Tenant:
    with tenant_context(tenant_id), session_scope() as db:
        tenant = db.query(Tenant).filter(Tenant.id == tenant_id).one_or_none()
        if tenant is None:
            raise AuthError("Your organisation could not be found. Contact support.")
        if tenant.status != "active":
            raise AuthError("Your organisation's account is suspended. Contact support.")
        db.expunge(tenant)
        return tenant


def tenant_is_active(tenant_id) -> bool:
    """Cheap re-check used to enforce a suspension without waiting for the token to expire."""
    try:
        load_active_tenant(tenant_id)
    except AuthError:
        return False
    return True


def _customer_session_from(tokens: dict, claims: dict) -> CustomerSession:
    identity = auth_client.identity_from_claims(claims)
    tenant = load_active_tenant(identity.tenant_id)
    return CustomerSession(identity, tenant.name, _tenant_config(tenant), tokens.get("refresh_token"),
                           int(claims["exp"]), tokens["access_token"])


def _operator_session_from(tokens: dict, claims: dict) -> OperatorSession:
    operator = auth_client.operator_from_claims(claims)
    return OperatorSession(operator, tokens.get("refresh_token"), int(claims["exp"]), tokens["access_token"])


def _customer_session(tokens: dict) -> CustomerSession:
    return _customer_session_from(tokens, auth_client.verify_access_token(tokens["access_token"]))


def _operator_session(tokens: dict) -> OperatorSession:
    return _operator_session_from(tokens, auth_client.verify_access_token(tokens["access_token"]))


def _guarded(throttle: LoginThrottle | RedisLoginThrottle, email: str, attempt):
    """Run a sign-in attempt under the failed-login limiter (wrong password, wrong account kind, etc.)."""
    throttle.check(email)
    try:
        session = attempt()
    except AuthError:
        throttle.record_failure(email)
        raise
    throttle.record_success(email)
    return session


_TENANT_RECHECK_S = 60
_tenant_seen: dict = {}            # tenant_id -> (checked_at, name, config); bounds the DB lookups on a per-request API


def customer_from_access_token(access_token: str) -> CustomerSession:
    """
    Authenticate one API request: verify the token, then confirm the tenant is still active. The tenant lookup is
    remembered for a minute, so a suspension takes effect within that time without a query on every request.
    """
    claims = auth_client.verify_access_token(access_token)
    identity = auth_client.identity_from_claims(claims)
    now = time.monotonic()
    hit = _tenant_seen.get(identity.tenant_id)
    if hit is None or now - hit[0] > _TENANT_RECHECK_S:
        try:
            tenant = load_active_tenant(identity.tenant_id)
        except AuthError:
            _tenant_seen.pop(identity.tenant_id, None)
            raise
        hit = (now, tenant.name, _tenant_config(tenant))
        _tenant_seen[identity.tenant_id] = hit
    return CustomerSession(identity, hit[1], hit[2], None, int(claims["exp"]))


def sign_in_customer(email: str, password: str) -> CustomerSession:
    return _guarded(_customer_throttle, email, lambda: _customer_session(auth_client.sign_in(email, password)))


def refresh_customer(refresh_token: str) -> CustomerSession:
    return _customer_session(auth_client.refresh(refresh_token))


def operator_from_access_token(access_token: str) -> Operator:
    """Authenticate one admin-API request: verify the token and confirm it is an operator, not a customer."""
    claims = auth_client.verify_access_token(access_token)
    return auth_client.operator_from_claims(claims)


def sign_in_operator(email: str, password: str) -> OperatorSession:
    try:
        session = _guarded(_operator_throttle, email, lambda: _operator_session(auth_client.sign_in(email, password)))
    except AuthError as e:
        audit.record("operator.sign_in", actor=email.strip().lower(), outcome="denied", detail={"reason": str(e)[:80]})
        raise
    audit.record("operator.sign_in", actor=session.operator.email)
    return session


def refresh_operator(refresh_token: str) -> OperatorSession:
    return _operator_session(auth_client.refresh(refresh_token))


@dataclass(frozen=True)
class SignedIn:
    """The outcome of the shared sign-in form: exactly one of the two sessions is set."""
    kind: str                                    # "customer" or "operator"
    customer: CustomerSession | None = None
    operator: OperatorSession | None = None


def _kind_of(claims: dict) -> str:
    """
    Which kind of account signed in. Decided ONLY from `app_metadata`, which can be written with the service-role key
    alone (a user cannot edit it), never from anything the person typed or chose on the form.
    """
    meta = claims.get("app_metadata") or {}
    if meta.get("role") == "platform_admin":
        if meta.get("tenant_id"):
            raise AuthError("This account is not set up correctly. Contact support.")   # an operator must belong to no tenant
        return "operator"
    return "customer"


def sign_in(email: str, password: str) -> SignedIn:
    """
    One sign-in for everyone: the password is checked once, then the account's own (trusted) claims decide whether
    it is an operator or belongs to a customer organisation. A failed attempt says nothing about which kind the
    address would have been, so the form cannot be used to discover operator accounts.
    """
    def attempt() -> SignedIn:
        tokens = auth_client.sign_in(email, password)
        claims = auth_client.verify_access_token(tokens["access_token"])
        if _kind_of(claims) == "operator":
            return SignedIn("operator", operator=_operator_session_from(tokens, claims))
        return SignedIn("customer", customer=_customer_session_from(tokens, claims))

    signed_in = _guarded(_login_throttle, email, attempt)
    if signed_in.operator is not None:
        audit.record("operator.sign_in", actor=signed_in.operator.operator.email)
    return signed_in
