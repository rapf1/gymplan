"""Consent endpoints and the FR-001 gate.

Identity always comes from the verified JWT (NFR-014); no route in this module
reads a user id from the body, the query string, or a client header.
"""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel, ConfigDict, field_validator

from app.auth.deps import current_user_id
from app.config import Settings
from app.db.session import user_transaction
from app.errors import STATUS_BLOCKED, ApiError
from app.privacy import ALL_PURPOSES, HEALTH_PURPOSES

router = APIRouter()

CurrentUser = Annotated[uuid.UUID, Depends(current_user_id)]


class ConsentIn(BaseModel):
    """Request body for API-01.

    ``extra="forbid"`` is the NFR-014 guard at the boundary: a caller who sends
    ``user_id`` (or anything else) is refused instead of having it silently
    ignored, so nobody can believe they addressed another account.
    """

    model_config = ConfigDict(extra="forbid")

    purpose: str
    doc_version: str

    @field_validator("purpose")
    @classmethod
    def _known_purpose(cls, value: str) -> str:
        if value not in ALL_PURPOSES:
            # PDP-001: the four purposes are fixed by PRD I3.
            raise ValueError("purpose tidak dikenal")
        return value

    @field_validator("doc_version")
    @classmethod
    def _non_empty(cls, value: str) -> str:
        if not value.strip():
            # PDP-004: the document version is evidence, so it cannot be blank.
            raise ValueError("doc_version wajib diisi")
        return value


def database_url(request: Request) -> str:
    settings: Settings = request.app.state.settings
    if not settings.database_url:
        raise RuntimeError("DATABASE_URL belum dikonfigurasi")
    return settings.database_url


@router.post("/consents", status_code=201)
def grant_consent(payload: ConsentIn, user_id: CurrentUser, request: Request) -> dict[str, object]:
    with user_transaction(database_url(request), user_id) as conn:
        # PRD B puts consent before the age check, and consents.user_id has a
        # foreign key to users. The row is created here WITHOUT a birth date
        # (migration 0003 made it nullable); API-02 fills it in, and only when
        # the age is eligible, so SAFE-001 still stores nothing for a refusal.
        # A placeholder date must never be used: it would corrupt every age and
        # BMR calculation downstream.
        conn.execute(
            "insert into users (id) values (%s) on conflict (id) do nothing",
            (user_id,),
        )
        row = conn.execute(
            "insert into consents (id, user_id, purpose, doc_version, granted_at) "
            "values (%s, %s, %s, %s, now()) "
            "returning id, purpose, doc_version, granted_at, withdrawn_at",
            (uuid.uuid4(), user_id, payload.purpose, payload.doc_version),
        ).fetchone()
        conn.commit()
    return {
        "id": str(row[0]),
        "purpose": row[1],
        "doc_version": row[2],
        "granted_at": row[3].isoformat(),
        "withdrawn_at": row[4].isoformat() if row[4] else None,
    }


DEFAULT_CONSENT_LIMIT = 50
MAX_CONSENT_LIMIT = 100


@router.get("/consents")
def list_consents(
    user_id: CurrentUser,
    request: Request,
    limit: int = Query(default=DEFAULT_CONSENT_LIMIT, ge=1, le=MAX_CONSENT_LIMIT),
    offset: int = Query(default=0, ge=0),
) -> dict[str, object]:
    """The caller's own consents, paginated, oldest first.

    RLS scopes this to ``app.user_id``; the explicit ``where`` keeps the intent
    in the query rather than relying on the policy alone (NFR-008).
    """
    with user_transaction(database_url(request), user_id) as conn:
        total = conn.execute(
            "select count(*) from consents where user_id = %s",
            (user_id,),
        ).fetchone()[0]
        rows = conn.execute(
            "select id, purpose, doc_version, granted_at, withdrawn_at from consents "
            "where user_id = %s order by granted_at, id "
            "limit %s offset %s",
            (user_id, limit, offset),
        ).fetchall()
    return {
        "consents": [
            {
                "id": str(r[0]),
                "purpose": r[1],
                "doc_version": r[2],
                "granted_at": r[3].isoformat(),
                "withdrawn_at": r[4].isoformat() if r[4] else None,
            }
            for r in rows
        ],
        "pagination": {"limit": limit, "offset": offset, "total": total},
    }


def health_gate(request: Request, user_id: CurrentUser) -> None:
    """FR-001: refuse to ask health questions without the health consents.

    Only the **latest** row per purpose counts. A withdrawn purpose must not be
    reopened by an older still-active row, so the resolution is explicitly
    order-aware (newest ``granted_at`` wins) instead of collecting every row
    that happens to have ``withdrawn_at is null``.
    """
    with user_transaction(database_url(request), user_id) as conn:
        rows = conn.execute(
            "select distinct on (purpose) purpose, withdrawn_at "
            "from consents where user_id = %s "
            "order by purpose, granted_at desc, id desc",
            (user_id,),
        ).fetchall()
    active = {purpose for purpose, withdrawn_at in rows if withdrawn_at is None}
    if not set(HEALTH_PURPOSES) <= active:
        raise ApiError(
            403, STATUS_BLOCKED, "Persetujuan pemrosesan data kesehatan diperlukan.", None
        )
