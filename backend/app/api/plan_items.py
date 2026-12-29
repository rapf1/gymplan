"""Exercise substitution endpoints (API-09, API-10, FR-005, FR-113, TC-005)."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, ConfigDict, field_validator

from app.api.consents import CurrentUser, database_url
from app.api.gates import health_data_gate
from app.db.session import user_transaction
from app.domain.exercises import (
    MAX_SUBSTITUTES,
    allowed_levels,
    canonical_muscle,
    filter_reasons,
    safe_media_url,
)
from app.errors import NO_FEASIBLE_PLAN, NOT_FOUND, ApiError

router = APIRouter()


class SubstituteIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    exercise_id: str

    @field_validator("exercise_id")
    @classmethod
    def _non_empty(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("exercise_id tidak boleh kosong")
        return cleaned


def _load_context(conn, user_id: uuid.UUID, item_id: uuid.UUID):
    """Fetch plan_item (RLS-scoped to owner), current exercise, profile, and active pain."""
    item_row = conn.execute(
        "select i.id, i.plan_session_id, i.position, i.exercise_id, i.sets, "
        "       i.rep_low, i.rep_high, i.rir_min, i.rest_seconds, i.load_kg, "
        "       e.pattern, e.primary_muscle "
        "from plan_items i "
        "join exercises e on e.id = i.exercise_id "
        "where i.id = %s",
        (item_id,),
    ).fetchone()
    if item_row is None:
        raise ApiError(404, NOT_FOUND, "Item rencana tidak ditemukan.", None)

    profile_row = conn.execute(
        "select equipment, experience_months from profiles where user_id = %s",
        (user_id,),
    ).fetchone()
    if profile_row is None:
        raise ApiError(404, NOT_FOUND, "Profil belum diisi.", None)

    pain_rows = conn.execute(
        "select area from injuries where user_id = %s and status = 'nyeri'",
        (user_id,),
    ).fetchall()
    equipment = {str(e).strip().lower() for e in (profile_row[0] or [])}
    experience_months = int(profile_row[1])
    active_pain = {str(r[0]).strip().lower() for r in pain_rows}
    return item_row, equipment, experience_months, active_pain


def _serialise_exercise(row) -> dict[str, object]:
    media = safe_media_url(row[9], row[10])
    return {
        "id": row[0],
        "name_id": row[1],
        "instructions_id": row[2],
        "pattern": row[3],
        "primary_muscle": row[4],
        "secondary_muscles": list(row[5]),
        "equipment": row[6],
        "level": row[7],
        "excluded_areas": list(row[8]),
        "media_url": media,
        "media_license": row[10] if media else None,
        "source": row[11],
        "reviewed_at": row[12].isoformat(),
    }


@router.get("/plan-items/{item_id}/substitutes")
def get_substitutes(
    item_id: uuid.UUID,
    user_id: CurrentUser,
    request: Request,
    _health: None = Depends(health_data_gate),  # noqa: B008
) -> dict[str, object]:
    """API-09: up to 5 reviewed substitutes matching FR-113, ordered alphabetically."""
    with user_transaction(database_url(request), user_id) as conn:
        item_row, equipment, experience_months, active_pain = _load_context(
            conn, user_id, item_id
        )
        current_id = item_row[3]
        pattern = item_row[10]
        primary_muscle = canonical_muscle(item_row[11])
        levels = list(allowed_levels(experience_months))

        # Parameterized FR-113 filter; array overlap (&&) blocks active pain areas.
        rows = conn.execute(
            "select id, name_id, instructions_id, pattern, primary_muscle, "
            "secondary_muscles, equipment, level, excluded_areas, media_url, "
            "media_license, source, reviewed_at "
            "from exercises "
            "where reviewed_at is not null "
            "  and id <> %s "
            "  and pattern = %s "
            "  and primary_muscle = %s "
            "  and lower(equipment) = any(%s) "
            "  and level = any(%s) "
            "  and not (excluded_areas && %s::text[]) "
            "order by lower(name_id), id "
            "limit %s",
            (
                current_id,
                pattern,
                primary_muscle,
                sorted(equipment),
                levels,
                sorted(active_pain),
                MAX_SUBSTITUTES,
            ),
        ).fetchall()

    return {"items": [_serialise_exercise(row) for row in rows]}


@router.patch("/plan-items/{item_id}")
def apply_substitute(
    item_id: uuid.UUID,
    payload: SubstituteIn,
    user_id: CurrentUser,
    request: Request,
    _health: None = Depends(health_data_gate),  # noqa: B008
) -> dict[str, object]:
    """API-10: replace a plan item's exercise only if it passes FR-004 and FR-113."""
    with user_transaction(database_url(request), user_id) as conn:
        item_row, equipment, experience_months, active_pain = _load_context(
            conn, user_id, item_id
        )
        ex_row = conn.execute(
            "select id, pattern, primary_muscle, equipment, level, excluded_areas, reviewed_at "
            "from exercises where id = %s",
            (payload.exercise_id,),
        ).fetchone()
        if ex_row is None:
            raise ApiError(404, NOT_FOUND, "Gerakan tidak ditemukan.", "exercise_id")

        reasons = filter_reasons(
            {
                "equipment": ex_row[3],
                "level": ex_row[4],
                "excluded_areas": ex_row[5] or [],
                "reviewed_at": ex_row[6],
            },
            equipment=equipment,
            experience_months=experience_months,
            active_pain_areas=active_pain,
        )
        if ex_row[1] != item_row[10]:
            reasons.append("pola")
        if canonical_muscle(ex_row[2]) != canonical_muscle(item_row[11]):
            reasons.append("otot_utama")
        if reasons:
            raise ApiError(
                422,
                NO_FEASIBLE_PLAN,
                f"Gerakan tidak lolos filter: {', '.join(reasons)}.",
                "exercise_id",
            )

        # Reset load_kg when changing exercises so e.g. a barbell load never
        # leaks onto a dumbbell or bodyweight substitute.
        reset_load = payload.exercise_id != item_row[3]
        updated = conn.execute(
            "update plan_items set exercise_id = %s, "
            "load_kg = case when %s then null else load_kg end "
            "where id = %s "
            "returning id, plan_session_id, position, exercise_id, sets, "
            "rep_low, rep_high, rir_min, rest_seconds, load_kg",
            (payload.exercise_id, reset_load, item_id),
        ).fetchone()
        conn.commit()

    return {
        "id": str(updated[0]),
        "plan_session_id": str(updated[1]),
        "position": updated[2],
        "exercise_id": updated[3],
        "sets": updated[4],
        "rep_low": updated[5],
        "rep_high": updated[6],
        "rir_min": updated[7],
        "rest_seconds": updated[8],
        "load_kg": float(updated[9]) if updated[9] is not None else None,
    }
