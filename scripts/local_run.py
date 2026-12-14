"""
Run any command against the LOCAL Docker database only, with a hard guard against reaching production.

    python scripts/local_run.py -- python -m backend.cli init-db
    python scripts/local_run.py -- pytest -m "unit or integration"

It forces the database and auth settings for the child process (real environment variables win over .env, see
backend/core/config.py: load_dotenv(override=False)), points auth at a dead local address so nothing can create users in
the hosted Supabase project, and refuses to start if anything still resolves to a non-local host.
"""
from __future__ import annotations

import os
import subprocess
import sys
from urllib.parse import urlparse

LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}
PORT = os.environ.get("PREDICTAX_LOCAL_DB_PORT", "5433")

FORCED = {
    "ENVIRONMENT": "development",
    "FORECAST_LOG": "1",             # exercise the forecast log locally; it is OFF by default everywhere else
    "DATABASE_URL": f"postgresql+psycopg2://predictax_app:predictax_app_dev@127.0.0.1:{PORT}/predictax",
    "ADMIN_DATABASE_URL": f"postgresql+psycopg2://predictax_owner:predictax_owner_dev@127.0.0.1:{PORT}/predictax",
    # Auth: the local GoTrue container from docker-compose.local.yml (never the hosted project). Users made here
    # exist only in the local database.
    "AUTH_BASE_URL": "http://127.0.0.1:9999",
    "SUPABASE_URL": "http://127.0.0.1:9999",
    "SUPABASE_ANON_KEY": "local-dummy",
    "SUPABASE_SERVICE_ROLE_KEY": "",          # blank: admin calls use a token signed with the local JWT secret
    "SUPABASE_JWT_SECRET": "local-only-jwt-secret-for-tests-0123456789abcdef",
    "REDIS_URL": "",
    "OPENAI_API_KEY": "",            # local work never spends OpenAI credits
    "UPLOAD_DIR": "./data/uploads-local",
    "MODEL_DIR": "models-local",
}


def assert_local(env: dict[str, str]) -> None:
    for key in ("DATABASE_URL", "ADMIN_DATABASE_URL", "AUTH_BASE_URL", "SUPABASE_URL"):
        host = urlparse(env[key]).hostname
        if host not in LOCAL_HOSTS:
            sys.exit(f"REFUSING: {key} resolves to {host!r}, not a local host. Nothing was run.")
    if "supabase.co" in " ".join(env.get(k, "") for k in FORCED):
        sys.exit("REFUSING: a hosted Supabase address is still in the environment. Nothing was run.")


def main() -> int:
    argv = sys.argv[1:]
    if argv[:1] == ["--"]:
        argv = argv[1:]
    if not argv:
        sys.exit("usage: python scripts/local_run.py -- <command...>")
    if argv[0] in ("python", "python3"):
        argv[0] = sys.executable          # the interpreter running this wrapper (the project's venv when launched from it)
    env = {**os.environ, **FORCED}
    assert_local(env)
    print(f"[local_run] database: 127.0.0.1:{PORT}/predictax (Docker); auth: local GoTrue; production: unreachable")
    return subprocess.call(argv, env=env)  # noqa: S603


if __name__ == "__main__":
    sys.exit(main())
