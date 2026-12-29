"""Daily target adherence reporting endpoint (API-16, FR-011, SAFE-014)."""

from __future__ import annotations

import datetime as dt

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, ConfigDict, field_validator

from app.api.consents import CurrentUser, database_url
from app.api.gates import health_data_gate
from app.db.session import user_transaction
from app.domain import rescreening
from app.errors import STATUS_BLOCKED, ApiError

router = APIRouter()


class AdherenceReportIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    day: dt.date
    followed_target: bool

    @field_validator("day")
    @classmethod
    def _not_future(cls, value: dt.date) -> dt.date:
        if value > rescreening.today_utc():
            raise ValueError("tanggal tidak boleh di masa depan")
        return value


@router.post("/adherence")
def report_adherence(
    payload: AdherenceReportIn,
    user_id: CurrentUser,
    request: Request,
    _health: None = Depends(health_data_gate),  # noqa: B008
) -> dict[str, object]:
    """API-16: record whether the user followed the nutrition target on ``day``."""
    with user_transaction(database_url(request), user_id) as conn:
        screening = conn.execute(
            "select nutrition_status from screenings where user_id = %s "
            "order by created_at desc, id desc limit 1",
            (user_id,),
        ).fetchone()
        if screening is None or screening[0] != "target":
            raise ApiError(
                403,
                STATUS_BLOCKED,
                "Laporan kepatuhan target gizi tidak tersedia pada status ini.",
                None,
            )

        conn.execute(
            "insert into adherence_reports (user_id, day, followed_target) "
            "values (%s, %s, %s) "
            "on conflict (user_id, day) do update set "
            "followed_target = excluded.followed_target",
            (user_id, payload.day, payload.followed_target),
        )
        conn.commit()

    return {"day": payload.day.isoformat(), "followed_target": payload.followed_target}
