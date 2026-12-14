"""
Operator-facing account management: create and configure customer accounts, their logins and status.

Every function here acts across tenants on purpose (it is what an operator is for), so it is reachable
only from the admin console, whose users must hold the platform_admin role.
"""
from __future__ import annotations

import re
import secrets
from typing import Any

from backend.auth import client as auth_client
from backend.core.errors import AuthError, InvalidSetting
from backend.core.security import validate_password
from backend.services import identity
from backend.tenancy import audit, provision
from backend.tenancy.settings import validate_config
from backend.tenancy.summary import account_summary

__all__ = ["AuthError", "InvalidSetting", "account_summary", "add_login", "audit_trail", "create_account",
           "delete_account", "get_account", "list_accounts", "list_logins", "reset_login_password", "set_account_plan", "set_account_status", "slugify",
           "update_account_settings"]

CURRENCY_SYMBOLS = {"USD": "$", "EUR": "€", "GBP": "£", "INR": "₹", "AED": "AED", "SAR": "SAR", "CHF": "CHF",
                    "CAD": "$", "AUD": "$", "JPY": "¥", "CNY": "¥"}
REGION_LABELS = ["Region", "State", "Province", "Emirate", "Bundesland", "County"]


def slugify(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:60]


def list_accounts() -> list[dict[str, Any]]:
    return provision.all_tenants()


def get_account(slug: str) -> dict[str, Any]:
    return provision.get_tenant(slug)


def create_account(name: str, slug: str, admin_email: str, admin_password: str | None, config: dict) -> dict:
    """Create an account and its first admin login. Returns the credentials (shown once by the caller)."""
    clean = validate_config(config)
    if admin_password:
        validate_password(admin_password)
    password = admin_password or secrets.token_urlsafe(12)
    slug = slug or slugify(name)
    try:
        created = provision.create_tenant(slug, name.strip(), admin_email.strip(), password, config=clean)
    except Exception:
        audit.record("account.create", tenant=slug, outcome="failed")
        raise
    audit.record("account.create", tenant=slug, detail={"name": name.strip(), "admin_email": admin_email.strip()})
    return created


def update_account_settings(slug: str, config: dict) -> dict:
    updated = provision.set_config(slug, validate_config(config))
    audit.record("account.settings", tenant=slug, detail={"keys": sorted(config)})
    return updated


def set_account_plan(slug: str, plan: str) -> None:
    tenant_id = provision.set_plan(slug, plan)
    identity.forget_tenant(tenant_id)
    audit.record("account.plan", tenant=slug, detail={"plan": plan})


def set_account_status(slug: str, status: str) -> None:
    provision.set_status(slug, status)
    audit.record("account.suspend" if status == "suspended" else "account.reactivate", tenant=slug)


def delete_account(slug: str, confirm_slug: str) -> dict:
    """Permanently delete an account and everything it owns. The caller must retype the slug to confirm."""
    if confirm_slug != slug:
        raise InvalidSetting("Type the account's short id exactly to confirm the deletion.")
    result = provision.delete_tenant(slug)
    audit.record("account.delete", tenant=slug, detail=result)
    return result


def list_logins(tenant_id) -> list[dict[str, Any]]:
    """The account's users (email, role, last sign-in, created)."""
    return [
        {"id": u["id"], "email": u["email"], "role": (u.get("app_metadata") or {}).get("role", ""),
         "last_sign_in": (u.get("last_sign_in_at") or "never")[:16], "created": (u.get("created_at") or "")[:10]}
        for u in auth_client.users_of_tenant(tenant_id)
    ]


def add_login(slug: str, email: str, password: str | None, role: str) -> dict:
    if password:
        validate_password(password)
    created = provision.add_user(slug, email.strip(), password or None, role)
    audit.record("login.add", tenant=slug, detail={"email": email.strip(), "role": role})
    return created


def reset_login_password(user_id: str) -> str:
    """Set a new random password and return it (shown once by the caller)."""
    new_password = secrets.token_urlsafe(12)
    auth_client.admin_set_password(user_id, new_password)
    audit.record("login.password_reset", detail={"user_id": user_id})
    return new_password


def audit_trail(limit: int = 200, account: str | None = None) -> list[dict[str, Any]]:
    return audit.recent_events(limit=limit, tenant=account)

