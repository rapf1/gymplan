"""Planning endpoints (T-023: FR-112, FR-114, FR-116, SAFE-004, SAFE-013).

Every route here is a pure computation over caller-supplied values: nothing is
stored, so they need authentication but not the health-data gates. Keeping them
stateless is what lets the client apply deload and queue rules while offline
(NFR-002) and still get the same answers the server would give.
"""

from __future__ import annotations

import datetime as dt

from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict, Field

from app.api.consents import CurrentUser
from app.domain.adherence import adherence, adherence_after_reschedule
from app.domain.deload import (
    deload_week,
    initial_week_rir,
    is_deload_week,
    measurement_week,
    needs_deload,
)
from app.domain.queue import next_session
from app.domain.rescreening import needs_rescreening

router = APIRouter()


class DeloadCheckIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    consecutive_weeks: int = Field(ge=0)
    e1rm_dropping: bool


class DeloadItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    exercise_id: str
    sets: int = Field(ge=1)
    rir_min: int = Field(ge=0, le=10)


class DeloadWeekIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    load: float | None = None
    items: list[DeloadItem]


class AdherenceIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    completed: int = Field(ge=0)
    planned: int = Field(ge=0)
    rescheduled: int = Field(default=0, ge=0)


class NextSessionIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    queue: list[str]
    completed: list[str]


class MeasurementWeekIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    study_weeks: int = Field(ge=1)


class InitialRirIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    recently_active: bool
    week: int = Field(ge=1)


class RescreeningIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    last_screened_on: dt.date
    days_since_last_training: int | None = Field(default=None, ge=0)
    new_symptom: bool


@router.post("/planning/deload-check")
def post_deload_check(payload: DeloadCheckIn, _user: CurrentUser) -> dict[str, bool]:
    return {
        "needs_deload": needs_deload(
            consecutive_weeks=payload.consecutive_weeks,
            e1rm_dropping=payload.e1rm_dropping,
        )
    }


@router.post("/planning/deload-week")
def post_deload_week(payload: DeloadWeekIn, _user: CurrentUser) -> dict[str, object]:
    return deload_week({
        "load": payload.load,
        "items": [item.model_dump() for item in payload.items],
    })


@router.post("/planning/measurement-week")
def post_measurement_week(payload: MeasurementWeekIn, _user: CurrentUser) -> dict[str, object]:
    week = measurement_week(payload.study_weeks)
    return {"week": week, "is_deload": is_deload_week(week)}


@router.post("/planning/initial-rir")
def post_initial_rir(payload: InitialRirIn, _user: CurrentUser) -> dict[str, int]:
    return {
        "rir_min": initial_week_rir(
            recently_active=payload.recently_active, week=payload.week
        )
    }


@router.post("/planning/next-session")
def post_next_session(payload: NextSessionIn, _user: CurrentUser) -> dict[str, str]:
    return {"next": next_session(payload.queue, payload.completed)}


@router.post("/planning/adherence")
def post_adherence(payload: AdherenceIn, _user: CurrentUser) -> dict[str, float]:
    value = (
        adherence_after_reschedule(
            completed=payload.completed,
            planned=payload.planned,
            rescheduled=payload.rescheduled,
        )
        if payload.rescheduled
        else adherence(completed=payload.completed, planned=payload.planned)
    )
    return {"adherence": value}


@router.post("/planning/rescreening")
def post_rescreening(payload: RescreeningIn, _user: CurrentUser) -> dict[str, bool]:
    """SAFE-004.

    The 90-day clause uses the *training* gap. The client sends it because only
    the client knows when the user last trained while offline (NFR-002).
    """
    from app.domain.rescreening import today_utc

    return {
        "needs_rescreening": needs_rescreening(
            last_screened_on=payload.last_screened_on,
            today=today_utc(),
            new_symptom=payload.new_symptom,
            days_since_last_training=payload.days_since_last_training,
        )
    }
