"""Body weight logging endpoint (API-14, FR-009, FR-215, SAFE-014, TC-009, TC-015)."""

from __future__ import annotations

import datetime as dt
import uuid

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.api.consents import CurrentUser, database_url
from app.api.gates import health_data_gate
from app.db.session import user_transaction
from app.domain import rescreening
from app.errors import CONFIRM_REQUIRED, STATUS_BLOCKED, ApiError

router = APIRouter()

OUTLIER_FRACTION = 0.05  # FR-215: >5% difference from 7-day average requires confirmation
DEFAULT_LIMIT = 50
MAX_LIMIT = 200


class BodyMetricIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    measured_on: dt.date
    weight_kg: float = Field(ge=35.0, le=250.0, allow_inf_nan=False)  # PRD B
    confirmed: bool = False

    @field_validator("measured_on")
    @classmethod
    def _not_future(cls, value: dt.date) -> dt.date:
        if value > rescreening.today_utc():
            raise ValueError("tanggal timbang tidak boleh di masa depan")
        return value

    @field_validator("weight_kg")
    @classmethod
    def _one_decimal(cls, value: float) -> float:
        if round(value, 1) != value:
            raise ValueError("berat harus satu angka di belakang koma")
        return value


def _require_weight_visible(conn, user_id: uuid.UUID) -> None:
    """SAFE-014 / TC-009: block weight read/write when nutrition_status is 'tersembunyi'."""
    row = conn.execute(
        "select nutrition_status from screenings where user_id = %s "
        "order by created_at desc, id desc limit 1",
        (user_id,),
    ).fetchone()
    if row is None:
        raise ApiError(403, STATUS_BLOCKED, "Skrining belum selesai.", None)
    if row[0] == "tersembunyi":
        raise ApiError(
            403,
            STATUS_BLOCKED,
            "Pencatatan berat badan disembunyikan pada status gizi ini.",
            None,
        )


@router.post("/body-metrics", status_code=201)
def record_body_metric(
    payload: BodyMetricIn,
    user_id: CurrentUser,
    request: Request,
    _health: None = Depends(health_data_gate),  # noqa: B008
) -> dict[str, object]:
    """API-14: save weight by date, requiring confirmation when >5% off 7-day mean."""
    with user_transaction(database_url(request), user_id) as conn:
        _require_weight_visible(conn, user_id)

        avg_row = conn.execute(
            "select avg(weight_kg) from body_metrics "
            "where user_id = %s "
            "  and measured_on > %s::date - 7 "
            "  and measured_on <= %s::date "
            "  and measured_on <> %s::date",
            (user_id, payload.measured_on, payload.measured_on, payload.measured_on),
        ).fetchone()
        avg_7d = float(avg_row[0]) if avg_row and avg_row[0] is not None else None

        if (
            avg_7d is not None
            and avg_7d > 0
            and abs(payload.weight_kg - avg_7d) / avg_7d > OUTLIER_FRACTION
            and not payload.confirmed
        ):
            raise ApiError(
                409,
                CONFIRM_REQUIRED,
                "Berat berbeda lebih dari 5% dari rata-rata 7 hari. Konfirmasi dulu.",
                "weight_kg",
            )

        row = conn.execute(
            "insert into body_metrics (id, user_id, measured_on, weight_kg) "
            "values (%s, %s, %s, %s) "
            "on conflict (user_id, measured_on) do update set weight_kg = excluded.weight_kg "
            "returning id, measured_on, weight_kg",
            (uuid.uuid4(), user_id, payload.measured_on, payload.weight_kg),
        ).fetchone()
        conn.commit()

    return {
        "id": str(row[0]),
        "measured_on": row[1].isoformat(),
        "weight_kg": float(row[2]),
        "confirmed": payload.confirmed,
    }


@router.get("/body-metrics")
def list_body_metrics(
    user_id: CurrentUser,
    request: Request,
    limit: int = Query(default=DEFAULT_LIMIT, ge=1, le=MAX_LIMIT),
    offset: int = Query(default=0, ge=0),
    _health: None = Depends(health_data_gate),  # noqa: B008
) -> dict[str, object]:
    """List user's own weight history, blocked on SAFE-014 hidden status."""
    with user_transaction(database_url(request), user_id) as conn:
        _require_weight_visible(conn, user_id)
        total = conn.execute(
            "select count(*) from body_metrics where user_id = %s",
            (user_id,),
        ).fetchone()[0]
        rows = conn.execute(
            "select id, measured_on, weight_kg from body_metrics "
            "where user_id = %s order by measured_on desc "
            "limit %s offset %s",
            (user_id, limit, offset),
        ).fetchall()

    return {
        "items": [
            {
                "id": str(r[0]),
                "measured_on": r[1].isoformat(),
                "weight_kg": float(r[2]),
            }
            for r in rows
        ],
        "pagination": {"limit": limit, "offset": offset, "total": total},
    }
