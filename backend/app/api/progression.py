"""Progression endpoints (T-022, FR-107, FR-110, SAFE-009, SAFE-010).

The rules live in ``app.domain.progression``; these routes expose them so the
server decides the next load instead of trusting a client to apply SAFE-009
itself. Both routes are pure computation on caller-supplied history -- they
store nothing -- so they need authentication but not the health-data gates
(a history of loads is not health data, and no row is written).
"""

from __future__ import annotations

from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict, Field

from app.api.consents import CurrentUser
from app.domain.progression import (
    MAX_LOAD_INCREASES_PER_WEEK,
    allowed_weekly_sets,
    increases_by_week,
    next_load,
)
from app.engine.training import floor_step, progress

router = APIRouter()


class HistoryEntry(BaseModel):
    model_config = ConfigDict(extra="forbid")

    load: float = Field(ge=0, le=600)
    reps: list[int]
    rir: list[int]
    week: int = Field(ge=1)


class NextLoadIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    exercise_id: str
    history: list[HistoryEntry]
    step_kg: float = Field(gt=0)
    rep_high: int = Field(ge=1)
    rir_min: int = Field(ge=0, le=10)


class WeeklySetsIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    previous_week_sets: int = Field(ge=0)
    target: int = Field(ge=0)


@router.post("/progression/next-load")
def post_next_load(payload: NextLoadIn, _user: CurrentUser) -> dict[str, object]:
    """FR-107 progression, with SAFE-009's weekly cap applied."""
    history = [entry.model_dump() for entry in payload.history]
    if not history:
        return {"load_kg": None, "rep_high": payload.rep_high, "blocked_by": None}

    load = next_load(history, step=payload.step_kg, high=payload.rep_high,
                     rir_min=payload.rir_min)

    # Report why a bump was withheld, so the client can explain it.
    last = history[-1]
    proposed, proposed_high = progress(
        float(last["load"]), payload.step_kg, last["reps"], last["rir"],
        payload.rep_high, payload.rir_min, payload.rep_high,
    )
    blocked = None
    if proposed > float(last["load"]) and load == float(last["load"]):
        if increases_by_week(history).get(last["week"], 0) >= MAX_LOAD_INCREASES_PER_WEEK:
            blocked = "safe_009"

    # FR-110: a prescribed load is always rounded DOWN to the equipment step.
    return {
        "load_kg": floor_step(load, payload.step_kg),
        "rep_high": proposed_high if load == float(last["load"]) else payload.rep_high,
        "blocked_by": blocked,
    }


@router.post("/progression/weekly-sets")
def post_weekly_sets(payload: WeeklySetsIn, _user: CurrentUser) -> dict[str, int]:
    """SAFE-010: how many sets per muscle may be added this week."""
    return {
        "allowed_sets": allowed_weekly_sets(
            previous_week_sets=payload.previous_week_sets, target=payload.target
        )
    }
