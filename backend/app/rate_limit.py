"""Per-user rate limiter for NFR-016 (60 req/min/user).

Provides a pluggable ``RateLimitStore`` protocol so a shared store (e.g. Redis)
can drop in when running multiple API instances. The default
``InMemoryRateLimitStore`` is thread-safe and suitable for single-instance
deployments, local dev, and automated tests.
"""

from __future__ import annotations

import threading
import time
from collections import deque
from typing import Protocol

from fastapi import Request

from app.auth.tokens import InvalidToken, verify_token
from app.config import Settings
from app.errors import RATE_LIMITED, error_response

DEFAULT_LIMIT_PER_MINUTE = 60
WINDOW_SECONDS = 60.0


class RateLimitStore(Protocol):
    def allow(self, key: str, *, limit: int, window_seconds: float, now: float) -> bool:
        """Record a request for ``key`` and return True if within ``limit``."""


class InMemoryRateLimitStore:
    """Thread-safe sliding-window in-memory rate limit store."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._hits: dict[str, deque[float]] = {}

    def allow(self, key: str, *, limit: int, window_seconds: float, now: float) -> bool:
        cutoff = now - window_seconds
        with self._lock:
            bucket = self._hits.get(key)
            if bucket is None:
                bucket = deque()
                self._hits[key] = bucket
            while bucket and bucket[0] <= cutoff:
                bucket.popleft()
            if len(bucket) >= limit:
                return False
            bucket.append(now)
            # Opportunistic cleanup to keep memory bounded for stale keys.
            if len(self._hits) > 4096:
                stale = [k for k, q in self._hits.items() if not q or q[-1] <= cutoff]
                for k in stale:
                    del self._hits[k]
            return True


def _rate_limit_key(request: Request, settings: Settings) -> str:
    """Key by verified JWT ``sub`` when valid, otherwise fall back to client IP.

    This NEVER grants authentication; it only buckets traffic for NFR-016.
    """
    auth_header = request.headers.get("Authorization")
    if auth_header and settings.auth_keys and settings.auth_algorithms:
        try:
            user_id = verify_token(
                auth_header,
                keys=settings.auth_keys,
                algorithms=settings.auth_algorithms,
                issuer=settings.auth_issuer,
                audience=settings.auth_audience,
                now=int(time.time()),
            )
            return f"user:{user_id}"
        except InvalidToken:
            pass
    host = request.client.host if request.client else "unknown"
    return f"ip:{host}"


def make_rate_limit_middleware(
    *,
    store: RateLimitStore | None = None,
    limit_per_minute: int = DEFAULT_LIMIT_PER_MINUTE,
):
    limiter = store if store is not None else InMemoryRateLimitStore()

    async def _rate_limit(request: Request, call_next):
        if limit_per_minute <= 0:
            return await call_next(request)
        settings: Settings = request.app.state.settings
        key = _rate_limit_key(request, settings)
        if not limiter.allow(
            key,
            limit=limit_per_minute,
            window_seconds=WINDOW_SECONDS,
            now=time.monotonic(),
        ):
            return error_response(
                429,
                RATE_LIMITED,
                "Terlalu banyak permintaan. Coba lagi dalam satu menit.",
                None,
            )
        return await call_next(request)

    return _rate_limit
