"""Correction endpoint (API-17, FR-011, FR-207, SAFE-007, SAFE-008, SAFE-005).

Height, sex and the current target come from the stored profile and target, not
from the request body: SAFE-007's BMI depends on height, so accepting a
client-supplied height would let a user talk the rule out of firing. Only the
weigh-ins, the adherence count, the cumulative correction and the current
calories are client-supplied.

Nothing is written here; the caller decides what to do with the result. That
keeps the scheduled job and the on-demand call identical.
"""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, ConfigDict, Field

from app.api.consents import CurrentUser, database_url
from app.api.gates import health_data_gate
from app.db.session import user_transaction
from app.domain.correction import evaluate_correction
from app.domain.research import apply_arm_to_correction
from app.errors import INVALID_FIELD, NOT_FOUND, STATUS_BLOCKED, ApiError

router = APIRouter()


class Weighins(BaseModel):
    model_config = ConfigDict(extra="forbid")

    weighins: list[float]


class CorrectionIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    week1: Weighins
    week2: Weighins
    days_followed: int = Field(ge=0, le=14)
    cumulative: int
    current_kcal: int = Field(gt=0)
    tdee_kcal: int | None = Field(default=None, gt=0)


@router.post("/corrections/evaluate")
def evaluate(
    payload: CorrectionIn,
    user_id: CurrentUser,
    request: Request,
    _gate: None = Depends(health_data_gate),  # noqa: B008
) -> dict[str, object]:
    with user_transaction(database_url(request), user_id) as conn:
        profile = conn.execute(
            "select sex_bmr, height_cm, goal from profiles where user_id = %s",
            (user_id,),
        ).fetchone()
        nutrition = conn.execute(
            "select nutrition_status from screenings where user_id = %s "
            "order by created_at desc, id desc limit 1",
            (user_id,),
        ).fetchone()
        arm_row = conn.execute(
            "select arm from research_enrollments "
            "where user_id = %s and withdrawn_at is null",
            (user_id,),
        ).fetchone()
    arm = arm_row[0] if arm_row else None

    if profile is None:
        raise ApiError(404, NOT_FOUND, "Profil belum diisi.", None)
    if nutrition is None or nutrition[0] != "target":
        # SAFE-014: no numbers at all when nutrition is held or hidden.
        raise ApiError(403, STATUS_BLOCKED, "Target gizi belum bisa dibuat.", None)

    sex, height_cm, goal = profile
    if height_cm is None:
        raise ApiError(
            400,
            INVALID_FIELD,
            "Tinggi badan wajib diisi untuk evaluasi koreksi.",
            "height_cm",
        )
    tdee = payload.tdee_kcal

    # SAFE-007 needs maintenance energy. Rather than trust the client or fall
    # back to the current (already-deficit) target -- which would make the rule
    # silently do nothing -- the TDEE comes from the engine using the stored
    # profile. A client-supplied value is accepted only as an override.
    if tdee is None:
        from app.api.nutrition import compute_tdee

        with user_transaction(database_url(request), user_id) as conn:
            tdee = compute_tdee(conn, user_id)

    result = evaluate_correction(
        goal=goal,
        week1=payload.week1.model_dump(),
        week2=payload.week2.model_dump(),
        days_followed=payload.days_followed,
        cumulative=payload.cumulative,
        sex=sex,
        current_kcal=payload.current_kcal,
        height_cm=float(height_cm),
        tdee_kcal=tdee,
    )
    delta_kcal, reason = apply_arm_to_correction(arm, result.correction_kcal, result.reason)
    if delta_kcal != result.correction_kcal:
        # Static research arm suppresses routine FR-207 adjustment (PRD L3).
        return {
            "correction_kcal": 0,
            "reason": reason,
            "message": "Kelompok studi statis: koreksi energi rutin dinonaktifkan.",
            "new_kcal": payload.current_kcal,
            "deficit_active": result.deficit_active,
        }
    return {
        "correction_kcal": result.correction_kcal,
        "reason": result.reason,
        "message": result.message,
        "new_kcal": result.new_kcal,
        "deficit_active": result.deficit_active,
    }


__all__ = ["router", "uuid"]
