"""Daily menu endpoint (API-13, FR-008, FR-209..FR-214, TC-008)."""

from __future__ import annotations

import datetime as dt
import json
import uuid

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.api.consents import CurrentUser, database_url
from app.api.gates import health_data_gate
from app.api.nutrition import _average_weight, _birth_date, latest_correction_kcal
from app.db.session import user_transaction
from app.domain import rescreening
from app.domain.age import age_on
from app.domain.fiber import fiber_and_water
from app.domain.foods import menu_disabled_by_allergy
from app.domain.menu import build_daily_menu
from app.engine import RULE_VERSION
from app.engine.nutrition import target as engine_target
from app.errors import INVALID_FIELD, NO_FEASIBLE_PLAN, NOT_FOUND, STATUS_BLOCKED, ApiError

router = APIRouter()


class MenuIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    day: dt.date
    city: str = Field(min_length=1, max_length=64)

    @field_validator("city")
    @classmethod
    def _clean_city(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("kota tidak boleh kosong")
        return cleaned


@router.post("/menus", status_code=201)
def create_menu(
    payload: MenuIn,
    user_id: CurrentUser,
    request: Request,
    _health: None = Depends(health_data_gate),  # noqa: B008
) -> dict[str, object]:
    """API-13: build and persist a daily meal plan honoring allergies, target, and budget."""
    today = rescreening.today_utc()
    with user_transaction(database_url(request), user_id) as conn:
        screening = conn.execute(
            "select nutrition_status from screenings where user_id = %s "
            "order by created_at desc, id desc limit 1",
            (user_id,),
        ).fetchone()
        if screening is None:
            raise ApiError(403, STATUS_BLOCKED, "Skrining belum selesai.", None)
        if screening[0] != "target":
            # FR-214: no menu on tanpa_target or tersembunyi.
            raise ApiError(
                403, STATUS_BLOCKED, "Saran menu tidak tersedia pada status gizi ini.", None
            )

        profile = conn.execute(
            "select sex_bmr, height_cm, onboarding_weight_kg, work_activity, goal, "
            "       training_days, allergies, diet_pattern, food_budget_idr "
            "from profiles where user_id = %s",
            (user_id,),
        ).fetchone()
        if profile is None:
            raise ApiError(404, NOT_FOUND, "Profil belum diisi.", None)

        (
            sex,
            height,
            onboarding_weight,
            work,
            goal,
            days,
            allergies,
            diet_pattern,
            budget_idr,
        ) = profile
        if height is None or onboarding_weight is None:
            raise ApiError(
                400,
                INVALID_FIELD,
                "Tinggi dan berat badan wajib diisi untuk menyusun menu.",
                "height_cm" if height is None else "weight_kg",
            )
        user_allergies = list(allergies or [])
        if menu_disabled_by_allergy(user_allergies):
            # FR-209: allergy 'lainnya' turns off automated menu suggestions.
            raise ApiError(
                422,
                NO_FEASIBLE_PLAN,
                "Saran menu dimatikan karena alergi 'lainnya'. Konsultasikan ke ahli gizi.",
                "allergies",
            )

        birth_date = _birth_date(conn, user_id)
        weight = _average_weight(conn, user_id, float(onboarding_weight))
        correction_kcal = latest_correction_kcal(conn, user_id)
        age = age_on(birth_date, today)
        result = engine_target(
            sex, age, height, weight, work, len(days), goal, correction_kcal=correction_kcal
        )
        fiber, water = fiber_and_water(age, sex)

        # Single query joining latest price for requested city (zero N+1).
        rows = conn.execute(
            "select f.id, f.name_id, f.role, f.portion_g, f.portion_label, "
            "       f.kcal, f.protein_g, f.fat_g, f.carb_g, f.allergens, "
            "       f.diet_tags, p.price_idr, p.surveyed_on "
            "from foods f "
            "left join lateral ("
            "  select price_idr, surveyed_on from food_prices "
            "  where food_id = f.id and lower(city) = lower(%s) "
            "  order by surveyed_on desc limit 1"
            ") p on true "
            "where p.price_idr is not null",
            (payload.city,),
        ).fetchall()

        catalog = [
            {
                "id": r[0],
                "name_id": r[1],
                "role": r[2],
                "portion_g": float(r[3]),
                "portion_label": r[4],
                "kcal": float(r[5]),
                "protein_g": float(r[6]),
                "fat_g": float(r[7]),
                "carb_g": float(r[8]),
                "allergens": list(r[9]) if r[9] is not None else None,
                "diet_tags": list(r[10]),
                "price_idr": r[11],
                "surveyed_on": r[12],
            }
            for r in rows
        ]

        menu = build_daily_menu(
            catalog,
            target_kcal=float(result["kcal"]),
            target_protein_g=float(result["protein_g"]),
            budget_idr=budget_idr,
            user_allergies=user_allergies,
            diet_pattern=diet_pattern,
            today=today,
        )
        if menu is None:
            raise ApiError(
                422,
                NO_FEASIBLE_PLAN,
                "Belum ada kombinasi menu aman yang memenuhi target energi dan protein.",
                None,
            )

        target_id = uuid.uuid4()
        conn.execute(
            "insert into nutrition_targets ("
            "id, user_id, rule_version, inputs, kcal, protein_g, fat_g, carb_g, "
            "fiber_g, water_ml, correction_kcal, valid_from"
            ") values (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
            (
                target_id,
                user_id,
                RULE_VERSION,
                json.dumps({
                    "sex_bmr": sex,
                    "age": age,
                    "height_cm": height,
                    "weight_kg": round(weight, 1),
                    "work_activity": work,
                    "training_days": len(days),
                    "goal": goal,
                }),
                result["kcal"],
                result["protein_g"],
                result["fat_g"],
                result["carb_g"],
                fiber,
                water,
                correction_kcal,
                payload.day,
            ),
        )
        meal_plan_id = uuid.uuid4()
        conn.execute(
            "insert into meal_plans (id, user_id, target_id, day, total_idr, shortfall_idr) "
            "values (%s,%s,%s,%s,%s,%s)",
            (
                meal_plan_id,
                user_id,
                target_id,
                payload.day,
                menu["total_idr"],
                menu["shortfall_idr"],
            ),
        )
        for meal in menu["meals"]:
            # Aggregate same (meal_no, food_id) in case a snack duplicates a meal item.
            by_food: dict[str, float] = {}
            for it in meal["items"]:
                fid = str(it["food_id"])
                by_food[fid] = by_food.get(fid, 0.0) + float(it["portions"])
            for fid, qty in by_food.items():
                conn.execute(
                    "insert into meal_plan_items (meal_plan_id, meal_no, food_id, portions) "
                    "values (%s,%s,%s,%s)",
                    (meal_plan_id, meal["meal_no"], fid, qty),
                )
        conn.commit()

    return {
        "id": str(meal_plan_id),
        "target_id": str(target_id),
        "day": payload.day.isoformat(),
        "city": payload.city,
        "rule_version": RULE_VERSION,
        **menu,
    }
