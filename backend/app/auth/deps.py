"""Authentication dependencies for FastAPI routes."""

from __future__ import annotations

import time
import uuid

from fastapi import Request

from app.auth.tokens import InvalidToken, verify_token
from app.config import Settings
from app.errors import UNAUTHENTICATED, ApiError


def current_user_id(request: Request) -> uuid.UUID:
    """Resolve the caller's identity from the verified JWT ``sub``.

    NFR-014: the id comes from the token and nowhere else. This function never
    reads ``request.query_params``, the body, or an ``X-User-Id`` header, and
    no other code should either.
    """
    settings: Settings = request.app.state.settings
    try:
        return verify_token(
            request.headers.get("Authorization"),
            keys=settings.auth_keys,
            algorithms=settings.auth_algorithms,
            issuer=settings.auth_issuer,
            audience=settings.auth_audience,
            now=int(time.time()),
        )
    except InvalidToken as exc:
        # The reason stays server-side; the client gets a uniform 401.
        raise ApiError(401, UNAUTHENTICATED, "Sesi tidak valid. Masuk ulang.", None) from exc
