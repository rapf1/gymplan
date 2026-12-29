"""Authenticated identity endpoint.

``GET /v1/me`` is the smallest endpoint that proves the two acceptance
criteria for T-010 at once: no token yields 401, and the returned identity
comes from the token, never from caller-supplied data (NFR-014).
"""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends

from app.auth.deps import current_user_id

router = APIRouter()

CurrentUser = Annotated[uuid.UUID, Depends(current_user_id)]


@router.get("/me")
def me(user_id: CurrentUser) -> dict[str, str]:
    return {"user_id": str(user_id)}
