"""Age check endpoint (API-02, SAFE-001).

Two behaviours matter and both are load-bearing:

* outside 19-60 the answer is ``eligible: false`` and **nothing is written**;
* inside the range the user row is created once, so the rest of onboarding has
  a row to attach to.

The date of birth itself is stored, because BMR needs it every time a plan or
target is produced (PRD E1).
"""

from __future__ import annotations

import datetime as dt
import uuid

from fastapi import APIRouter, Request
from pydantic import BaseModel, ConfigDict, field_validator

from app.api.consents import CurrentUser, database_url
from app.db.session import user_transaction
from app.domain.age import is_eligible

router = APIRouter()


class AgeIn(BaseModel):
    """Request body for API-02.

    A future date is impossible input, not an age refusal, so it is rejected at
    the boundary (PRD I7: 400 INVALID_FIELD) instead of producing a misleading
    ``eligible: false`` that a user would read as "you are too young".
    """

    model_config = ConfigDict(extra="forbid")

    birth_date: dt.date

    @field_validator("birth_date")
    @classmethod
    def _not_future(cls, value: dt.date) -> dt.date:
        if value > today_utc():
            raise ValueError("tanggal lahir tidak boleh di masa depan")
        return value


def today_utc() -> dt.date:
    """The clock lives here so tests can pin it.

    The rule engine itself never reads the clock (CLAUDE.md); this is the API
    layer, which legitimately needs "today" in UTC to compute age.
    """
    return dt.datetime.now(dt.timezone.utc).date()


@router.post("/age-check")
def age_check(payload: AgeIn, user_id: CurrentUser, request: Request) -> dict[str, bool]:
    eligible = is_eligible(payload.birth_date, today_utc())
    if not eligible:
        # SAFE-001: refuse without storing anything, including the date itself.
        return {"eligible": False}

    with user_transaction(database_url(request), user_id) as conn:
        conn.execute(
            "insert into users (id, birth_date) values (%s, %s) "
            "on conflict (id) do update set birth_date = excluded.birth_date",
            (user_id, payload.birth_date),
        )
        conn.commit()
    return {"eligible": True}


__all__ = ["router", "AgeIn", "uuid"]
