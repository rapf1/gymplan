"""Profile endpoints (API-05)."""

from __future__ import annotations

import json

from fastapi import APIRouter, Depends, Request

from app.api.consents import CurrentUser, database_url
from app.api.gates import health_data_gate
from app.api.profile_models import ProfileIn, as_output
from app.db.session import user_transaction
from app.errors import INVALID_FIELD, NOT_FOUND, ApiError

router = APIRouter()

COLUMNS = (
    "sex_bmr", "height_cm", "onboarding_weight_kg", "work_activity",
    "recently_active", "experience_months", "goal", "training_days",
    "session_minutes", "equipment", "allergies", "diet_pattern",
    "food_budget_idr",
)


def _serialise(row, injuries: list[dict]) -> dict[str, object]:
    profile = {
        "sex_bmr": row[0],
        "height_cm": row[1],
        "weight_kg": float(row[2]) if row[2] is not None else None,
        "work_activity": row[3],
        "recently_active": row[4],
        "experience_months": row[5],
        "goal": row[6],
        "training_days": list(row[7]),
        "session_minutes": row[8],
        "equipment": list(row[9]),
        "allergies": list(row[10]),
        "diet_pattern": row[11],
        "food_budget_idr": row[12],
    }
    return as_output(profile, injuries)


@router.put("/profile")
def put_profile(
    payload: ProfileIn,
    user_id: CurrentUser,
    request: Request,
    _gate: None = Depends(health_data_gate),  # noqa: B008
) -> dict[str, object]:
    """API-05: full replace, including the injury list."""
    with user_transaction(database_url(request), user_id) as conn:
        screening = conn.execute(
            "select nutrition_status from screenings where user_id = %s "
            "order by created_at desc, id desc limit 1",
            (user_id,),
        ).fetchone()
        hidden_nutrition = screening is not None and screening[0] == "tersembunyi"
        if hidden_nutrition:
            # PRD B + SAFE-014: do not store height/weight when nutrition is hidden.
            stored_height = None
            stored_weight = None
        else:
            if payload.height_cm is None:
                raise ApiError(400, INVALID_FIELD, "Tinggi badan wajib diisi.", "height_cm")
            if payload.weight_kg is None:
                raise ApiError(400, INVALID_FIELD, "Berat badan wajib diisi.", "weight_kg")
            stored_height = payload.height_cm
            stored_weight = payload.weight_kg

        conn.execute(
            """
            insert into profiles (
                user_id, sex_bmr, height_cm, onboarding_weight_kg, work_activity,
                recently_active, experience_months, goal, training_days,
                session_minutes, equipment, allergies, diet_pattern, food_budget_idr
            ) values (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            on conflict (user_id) do update set
                sex_bmr = excluded.sex_bmr,
                height_cm = excluded.height_cm,
                onboarding_weight_kg = excluded.onboarding_weight_kg,
                work_activity = excluded.work_activity,
                recently_active = excluded.recently_active,
                experience_months = excluded.experience_months,
                goal = excluded.goal,
                training_days = excluded.training_days,
                session_minutes = excluded.session_minutes,
                equipment = excluded.equipment,
                allergies = excluded.allergies,
                diet_pattern = excluded.diet_pattern,
                food_budget_idr = excluded.food_budget_idr,
                updated_at = now()
            """,
            (
                user_id, payload.sex_bmr, stored_height, stored_weight,
                payload.work_activity, payload.recently_active,
                payload.experience_months, payload.goal, payload.training_days,
                payload.session_minutes, payload.equipment, payload.allergies,
                payload.diet_pattern, payload.food_budget_idr,
            ),
        )
        # PUT replaces: clear first so a removed injury really disappears.
        conn.execute("delete from injuries where user_id = %s", (user_id,))
        for injury in payload.injuries:
            conn.execute(
                "insert into injuries (user_id, area, status) values (%s, %s, %s) "
                "on conflict (user_id, area) do update set status = excluded.status, "
                "updated_at = now()",
                (user_id, injury.area, injury.status),
            )
        conn.commit()

        row, injuries = _read(conn, user_id)
    return _serialise(row, injuries)


@router.get("/profile")
def get_profile(
    user_id: CurrentUser,
    request: Request,
    _gate: None = Depends(health_data_gate),  # noqa: B008
) -> dict[str, object]:
    with user_transaction(database_url(request), user_id) as conn:
        row, injuries = _read(conn, user_id)
    if row is None:
        raise ApiError(404, NOT_FOUND, "Profil belum diisi.", None)
    return _serialise(row, injuries)


def _read(conn, user_id):
    row = conn.execute(
        f"select {', '.join(COLUMNS)} from profiles where user_id = %s", (user_id,)
    ).fetchone()
    injuries = [
        {"area": r[0], "status": r[1]}
        for r in conn.execute(
            "select area, status from injuries where user_id = %s order by area", (user_id,)
        ).fetchall()
    ]
    return row, injuries


__all__ = ["router", "json"]
