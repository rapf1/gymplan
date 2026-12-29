"""Nutrition target endpoint (API-12, FR-007, FR-012).

All arithmetic lives in ``app.engine``; this module only gathers inputs, calls
the engine, and explains the result. Nothing here recomputes a calorie
(CLAUDE.md), and FR-012 requires every published number to carry its formula,
inputs, evidence label, sources, and limitation.
"""

from __future__ import annotations

import datetime as dt
import uuid

from fastapi import APIRouter, Depends, Request

from app.api.consents import CurrentUser, database_url
from app.api.gates import health_data_gate
from app.db.session import user_transaction
from app.domain.age import age_on
from app.domain.fiber import fiber_and_water
from app.domain.rescreening import today_utc
from app.engine import RULE_VERSION
from app.engine.nutrition import (
    bmr as engine_bmr,
)
from app.engine.nutrition import (
    pal as engine_pal,
)
from app.engine.nutrition import (
    round_half_up,
)
from app.engine.nutrition import (
    target as engine_target,
)
from app.errors import INVALID_FIELD, NOT_FOUND, STATUS_BLOCKED, ApiError

router = APIRouter()


def _latest_screening(conn, user_id: uuid.UUID):
    return conn.execute(
        "select nutrition_status from screenings where user_id = %s "
        "order by created_at desc, id desc limit 1",
        (user_id,),
    ).fetchone()


def _profile(conn, user_id: uuid.UUID):
    return conn.execute(
        "select sex_bmr, height_cm, onboarding_weight_kg, work_activity, goal, "
        "       training_days "
        "from profiles where user_id = %s",
        (user_id,),
    ).fetchone()


def _average_weight(conn, user_id: uuid.UUID, fallback: float) -> float:
    """PRD F2: 7-day average weight, or the onboarding weight if none yet."""
    cutoff = today_utc() - dt.timedelta(days=7)
    row = conn.execute(
        "select avg(weight_kg) from body_metrics "
        "where user_id = %s and measured_on > %s",
        (user_id, cutoff),
    ).fetchone()
    return float(row[0]) if row and row[0] is not None else fallback


def _birth_date(conn, user_id: uuid.UUID) -> dt.date:
    """The stored date of birth, refusing when the age check has not run.

    After migration 0003 a ``users`` row can exist with a NULL birth date (the
    consent creates it). Returning NULL here would blow up inside age_on as a
    500, so the missing-birth-date case is reported as the gate failure it is.
    """
    row = conn.execute("select birth_date from users where id = %s", (user_id,)).fetchone()
    if row is None or row[0] is None:
        raise ApiError(
            403, STATUS_BLOCKED, "Cek usia belum dilakukan. Selesaikan pendaftaran dulu.", None
        )
    return row[0]


def latest_correction_kcal(conn, user_id: uuid.UUID) -> int:
    """Return the latest stored two-weekly energy correction (FR-207), or 0."""
    row = conn.execute(
        "select correction_kcal from nutrition_targets "
        "where user_id = %s "
        "order by valid_from desc, created_at desc, id desc limit 1",
        (user_id,),
    ).fetchone()
    return int(row[0]) if row and row[0] is not None else 0


def _round_one_decimal(value: float) -> float:
    return round_half_up(value * 10, 1) / 10


def explain(sex: str, age: int, height: float, weight: float, work: str,
            days: int, goal: str, result: dict, correction_kcal: int = 0) -> list[dict]:
    """FR-012: one entry per number, with formula, inputs, label, sources, limits.

    The formula strings are generated from the same inputs the engine used, and
    a test re-evaluates them, so a published formula cannot drift from the
    published value.
    """
    bmi = result["bmi"]
    sign = "+" if sex == "pria" else "-"
    constant = 5 if sex == "pria" else 161
    pal_value = engine_pal(work, days)
    corr_suffix = ""
    if correction_kcal > 0:
        corr_suffix = f" + {correction_kcal}"
    elif correction_kcal < 0:
        corr_suffix = f" − {abs(correction_kcal)}"

    items = [
        {
            "item": "bmr",
            "formula": f"10×{weight:g} + 6.25×{height:g} − 5×{age} {sign} {constant}",
            "value": _round_one_decimal(engine_bmr(sex, weight, height, age)),
            "label": "PAPER",
            "sources": ["E-01", "E-02", "E-03"],
            "limitation": "Belum divalidasi pada orang Indonesia.",
        },
        {
            "item": "tdee",
            "formula": f"BMR × {pal_value:g}{corr_suffix}",
            "value": _round_one_decimal(result["tdee"]),
            "label": "ASUMSI",
            "sources": ["E-04"],
            "limitation": "PAL per kelompok pekerjaan, bukan pengukuran individu.",
        },
        {
            "item": "energy",
            "formula": _energy_formula(goal, bmi, weight),
            "value": result["kcal"],
            "label": "PAPER",
            "sources": ["E-05", "E-06", "E-07", "E-08"],
            "limitation": "Batas bawah 1200/1500 kkal dan defisit maksimal 500 kkal "
            "dari pedoman Amerika, penerapan di Indonesia masih asumsi.",
        },
        {
            "item": "protein",
            "formula": f"1,6 × min({weight:g}; 27,5 × (({height:g}/100))²)",
            "value": result["protein_g"],
            "label": "PAPER",
            "sources": ["N-01"],
            "limitation": "Berat acuan dibatasi 27,5 × tinggi kuadrat (asumsi).",
        },
        {
            "item": "fat",
            "formula": f"{result['kcal']} × 0,25 ÷ 9",
            "value": result["fat_g"],
            "label": "PEDOMAN",
            "sources": ["N-02"],
            "limitation": "Titik 25% energi adalah asumsi, batas pedoman ≤30%.",
        },
        {
            "item": "carb",
            "formula": f"({result['kcal']} − 4×{result['protein_g']} − 9×{result['fat_g']}) ÷ 4",
            "value": result["carb_g"],
            "label": "PEDOMAN",
            "sources": ["N-02"],
            "limitation": "Sisa energi setelah protein dan lemak.",
        },
    ]
    return items


def _energy_formula(goal: str, bmi: float, weight: float) -> str:
    if goal == "turun_lemak" and bmi >= 18.5:
        return f"TDEE − min(500; 0,005×{weight:g}×7700 ÷ 7)"
    if goal == "turun_lemak":
        return "TDEE (IMT < 18,5: defisit dihentikan, SAFE-007)"
    if goal == "naik_otot" and bmi < 27.5:
        return "TDEE × 1,10"
    if goal == "naik_otot":
        return "TDEE (IMT ≥ 27,5: tanpa surplus)"
    return "TDEE"


def compute_tdee(conn, user_id: uuid.UUID) -> int:
    """Maintenance energy (TDEE) from the stored profile, via the engine.

    Shared by the nutrition endpoint and the correction rule so SAFE-007 uses
    exactly the same maintenance figure the user's target was built from.
    """
    profile = _profile(conn, user_id)
    if profile is None:
        raise ApiError(404, NOT_FOUND, "Profil belum diisi.", None)
    if profile[1] is None or profile[2] is None:
        raise ApiError(
            400,
            INVALID_FIELD,
            "Tinggi dan berat badan wajib diisi untuk menghitung kebutuhan energi.",
            "height_cm" if profile[1] is None else "weight_kg",
        )
    birth_date = _birth_date(conn, user_id)
    weight = _average_weight(conn, user_id, float(profile[2]))
    sex, height, _w, work, _goal, days = profile
    age = age_on(birth_date, today_utc())
    result = engine_target(sex, age, height, weight, work, len(days), _goal)
    return int(round_half_up(result["tdee"], 10))


@router.get("/nutrition/target")
def get_target(
    user_id: CurrentUser,
    request: Request,
    _gate: None = Depends(health_data_gate),  # noqa: B008
) -> dict[str, object]:
    with user_transaction(database_url(request), user_id) as conn:
        screening = _latest_screening(conn, user_id)
        if screening is None:
            raise ApiError(403, STATUS_BLOCKED, "Skrining belum selesai.", None)
        if screening[0] != "target":
            # SAFE-014: no numbers at all, not a zeroed target (and before reading NULL weight).
            raise ApiError(403, STATUS_BLOCKED, "Target gizi belum bisa dibuat.", None)
        profile = _profile(conn, user_id)
        if profile is None:
            raise ApiError(404, NOT_FOUND, "Profil belum diisi.", None)
        if profile[1] is None or profile[2] is None:
            raise ApiError(
                400,
                INVALID_FIELD,
                "Tinggi dan berat badan wajib diisi untuk menghitung target gizi.",
                "height_cm" if profile[1] is None else "weight_kg",
            )
        birth_date = _birth_date(conn, user_id)
        weight = _average_weight(conn, user_id, float(profile[2]))
        correction_kcal = latest_correction_kcal(conn, user_id)

    sex, height, _onboarding_weight, work, goal, days = profile
    age = age_on(birth_date, today_utc())

    result = engine_target(
        sex, age, height, weight, work, len(days), goal, correction_kcal=correction_kcal
    )
    fiber, water = fiber_and_water(age, sex)

    return {
        "user_id": str(user_id),
        "target": {
            "kcal": result["kcal"],
            "protein_g": result["protein_g"],
            "fat_g": result["fat_g"],
            "carb_g": result["carb_g"],
            "fiber_g": fiber,
            "water_ml": water,
        },
        "correction_kcal": correction_kcal,
        "explain": explain(
            sex, age, height, weight, work, len(days), goal, result, correction_kcal
        ),
        "notes": result["notes"],
        "rule_version": RULE_VERSION,
    }
