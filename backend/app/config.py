"""Application settings.

Everything comes from the environment or an explicit injection. There is no
built-in auth secret: an app started without auth configuration must fail
loudly rather than silently accept tokens nobody can verify.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field


@dataclass(frozen=True)
class Settings:
    # kid -> verification key (bytes for HS*, the PEM text for RS*).
    auth_keys: dict[str, object] = field(default_factory=dict)
    auth_algorithms: list[str] = field(default_factory=list)
    auth_issuer: str | None = None
    auth_audience: str | None = None
    api_cors_origin: str | None = None
    database_url: str | None = None
    enable_diagnostics: bool = False
    rate_limit_per_minute: int = 60


def load_settings(env: dict[str, str] | None = None) -> Settings:
    """Build settings from the environment. Never reads a .env file."""
    e = os.environ if env is None else env

    keys: dict[str, object] = {}
    raw_jwks = e.get("AUTH_JWKS")
    if raw_jwks:
        # Only public verification material belongs here.
        for jwk in json.loads(raw_jwks).get("keys", []):
            kid = jwk.get("kid")
            if kid:
                keys[kid] = jwk
    raw_secret = e.get("AUTH_SECRET")
    if raw_secret:
        keys.setdefault("default", raw_secret.encode())

    algorithms = [a.strip() for a in (e.get("AUTH_ALGORITHMS") or "").split(",") if a.strip()]

    env_name = e.get("ENV", "").strip().lower()
    diag_flag = e.get("ENABLE_DIAGNOSTICS", "").strip().lower() in {"1", "true", "yes"}
    return Settings(
        auth_keys=keys,
        auth_algorithms=algorithms,
        auth_issuer=e.get("AUTH_ISSUER") or None,
        auth_audience=e.get("AUTH_AUDIENCE") or None,
        api_cors_origin=e.get("API_CORS_ORIGIN") or None,
        database_url=e.get("DATABASE_URL") or None,
        enable_diagnostics=(diag_flag or env_name in {"dev", "development", "test", "local"}),
        rate_limit_per_minute=int(e.get("RATE_LIMIT_PER_MINUTE", "60")),
    )
