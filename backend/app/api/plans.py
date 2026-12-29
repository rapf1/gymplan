"""Training plan builder (API-06/07, FR-003, FR-101..FR-105).

The split, set counts and capacity all come from ``app.engine.training``. This
module only translates a profile into engine arguments and persists the result.

Exercise selection (FR-004/FR-113) belongs to T-030/T-031; until the catalog
exists the plan stores the movement *pattern* in ``exercise_id`` free text would
break the FK, so a plan_item is only written once a matching reviewed exercise
is available. When the catalog is empty the endpoint says so with
422 NO_FEASIBLE_PLAN rather than storing a plan nobody can perform.
"""

from __future__ import annotations

import datetime as dt
import json
import math
import uuid

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, ConfigDict, field_validator

from app.api.consents import CurrentUser, database_url
from app.api.gates import health_data_gate
from app.api.screenings import plan_gate
from app.db.session import user_transaction
from app.domain import rescreening
from app.domain.exercises import allowed_levels
from app.domain.research import apply_arm_to_weekly_sets
from app.engine import RULE_VERSION
from app.engine.training import capacity, load_after_gap
from app.engine.training import plan as engine_plan
from app.errors import NO_FEASIBLE_PLAN, NOT_FOUND, ApiError

router = APIRouter()

REST_SECONDS = 90  # PRD D2 heuristik default for hypertrophy/beginner

# FR-110 default rounding step (kg) by equipment.
DEFAULT_LOAD_STEPS: dict[str, float] = {
    "barbell": 2.5,
    "dumbbell": 2.0,
    "mesin": 5.0,
    "kabel": 5.0,
    "kettlebell": 4.0,
}


class ReorganizeIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    training_days: list[int] | None = None

    @field_validator("training_days")
    @classmethod
    def _validate_days(cls, value: list[int] | None) -> list[int] | None:
        if value is None:
            return None
        if not 2 <= len(set(value)) <= 6:
            raise ValueError("hari latihan harus 2-6 hari")
        if any(d not in range(0, 7) for d in value):
            raise ValueError("hari latihan harus 0-6 (Senin-Minggu)")
        return sorted(set(value))


def _set_bounds(goal: str, experience_months: int) -> tuple[int, int, int]:
    """(base sets, max sets, weekly target) per PRD D2/F4."""
    beginner = experience_months < 12
    if goal == "kekuatan":
        return (3, 3, 6 if beginner else 10)
    if beginner:
        return (2, 3, 6)
    return (3, 4, 10)


def _rest_seconds(goal: str, experience_months: int) -> int:
    """PRD D2: strength rests longer than hypertrophy."""
    beginner = experience_months < 12
    if goal == "kekuatan":
        return 150 if beginner else 180
    return 90


def _catalog(
    conn,
    *,
    equipment: set[str],
    experience_months: int,
    active_pain: set[str],
) -> tuple[bool, dict[str, str]]:
    """Return (has_any_reviewed_exercises, pattern -> eligible exercise_id)."""
    has_any = conn.execute(
        "select exists (select 1 from exercises where reviewed_at is not null)"
    ).fetchone()[0]
    if not has_any:
        return False, {}
    rows = conn.execute(
        "select id, pattern from exercises "
        "where reviewed_at is not null "
        "  and lower(equipment) = any(%s) "
        "  and level = any(%s) "
        "  and not (excluded_areas && %s::text[]) "
        "order by lower(name_id), id",
        (sorted(equipment), list(allowed_levels(experience_months)), sorted(active_pain)),
    ).fetchall()
    mapping: dict[str, str] = {}
    for exercise_id, pattern in rows:
        mapping.setdefault(pattern, exercise_id)
    return True, mapping


@router.post("/plans", status_code=201)
def create_plan(
    user_id: CurrentUser,
    request: Request,
    _gate: None = Depends(plan_gate),  # noqa: B008
    _health: None = Depends(health_data_gate),  # noqa: B008
) -> dict[str, object]:
    with user_transaction(database_url(request), user_id) as conn:
        # Lock the user's profile row to serialize concurrent plan changes
        # against the one_active_plan partial unique index.
        profile = conn.execute(
            "select goal, experience_months, training_days, session_minutes, equipment "
            "from profiles where user_id = %s for update",
            (user_id,),
        ).fetchone()
        if profile is None:
            raise ApiError(404, NOT_FOUND, "Profil belum diisi.", None)
        pain_rows = conn.execute(
            "select area from injuries where user_id = %s and status = 'nyeri'",
            (user_id,),
        ).fetchall()

        goal, experience, days, minutes, equip_list = profile
        equipment = {str(e).strip().lower() for e in (equip_list or [])}
        active_pain = {str(r[0]).strip().lower() for r in pain_rows}
        has_catalog, catalog = _catalog(
            conn,
            equipment=equipment,
            experience_months=int(experience),
            active_pain=active_pain,
        )

        rest = _rest_seconds(goal, experience)
        base, maximum, weekly = _set_bounds(goal, experience)
        arm_row = conn.execute(
            "select arm from research_enrollments "
            "where user_id = %s and withdrawn_at is null",
            (user_id,),
        ).fetchone()
        arm = arm_row[0] if arm_row else None
        # PRD L3: static research arm holds weekly volume at initial base sets.
        weekly = apply_arm_to_weekly_sets(arm, base_sets=base, adaptive_sets=weekly)
        result = engine_plan(len(days), minutes, rest, base, maximum, weekly)

        missing = sorted({
            pattern for _, exercises in result["sessions"] for pattern, _ in exercises
            if pattern not in catalog
        })
        if has_catalog and missing:
            raise ApiError(
                422, NO_FEASIBLE_PLAN,
                f"Belum ada gerakan yang lolos filter (alat/level/cedera) untuk pola: "
                f"{', '.join(missing)}.",
                None,
            )

        conn.execute(
            "update plans set status = 'arsip' where user_id = %s and status = 'aktif'",
            (user_id,),
        )
        plan_row = conn.execute(
            "insert into plans (id, user_id, rule_version, status, warnings) "
            "values (%s, %s, %s, 'aktif', %s) returning id, rule_version, status",
            (uuid.uuid4(), user_id, RULE_VERSION, json.dumps(result["warnings"])),
        ).fetchone()

        sessions = []
        for order, (template, exercises) in enumerate(result["sessions"]):
            session_id = uuid.uuid4()
            conn.execute(
                "insert into plan_sessions (id, plan_id, queue_order, template) "
                "values (%s, %s, %s, %s)",
                (session_id, plan_row[0], order, template),
            )
            items = []
            for position, (pattern, sets) in enumerate(exercises):
                if pattern in catalog:
                    conn.execute(
                        "insert into plan_items (id, plan_session_id, position, exercise_id, "
                        "sets, rep_low, rep_high, rir_min, rest_seconds) "
                        "values (%s, %s, %s, %s, %s, %s, %s, %s, %s)",
                        (uuid.uuid4(), session_id, position, catalog[pattern], sets,
                         _rep_low(goal, pattern), _rep_high(goal, pattern),
                         _rir_min(experience), rest),
                    )
                items.append({"pattern": pattern, "sets": sets,
                              "exercise_id": catalog.get(pattern)})
            sessions.append({"id": str(session_id), "template": template, "items": items})

        conn.commit()
    return {
        "id": str(plan_row[0]),
        "rule_version": plan_row[1],
        "status": plan_row[2],
        "capacity": result["capacity"],
        "sessions": sessions,
        "warnings": result["warnings"],
        "volume": result["volume"],
    }


def _compound(pattern: str) -> bool:
    return pattern in {"squat", "hinge", "lunge", "h_push", "v_push", "h_pull", "v_pull"}


def _rep_low(goal: str, pattern: str) -> int:
    if goal == "kekuatan":
        return 3 if _compound(pattern) else 8
    return 8 if _compound(pattern) else 10


def _rep_high(goal: str, pattern: str) -> int:
    if goal == "kekuatan":
        return 6 if _compound(pattern) else 12
    return 12 if _compound(pattern) else 15


def _rir_min(experience_months: int) -> int:
    return 2 if experience_months < 12 else 1


@router.get("/plans/current")
def current_plan(
    user_id: CurrentUser,
    request: Request,
    _health: None = Depends(health_data_gate),  # noqa: B008
) -> dict[str, object]:
    with user_transaction(database_url(request), user_id) as conn:
        plan_row = conn.execute(
            "select id, rule_version, status, warnings from plans "
            "where user_id = %s and status = 'aktif'",
            (user_id,),
        ).fetchone()
        if plan_row is None:
            raise ApiError(404, NOT_FOUND, "Belum ada rencana.", None)

        session_rows = conn.execute(
            "select id, template from plan_sessions where plan_id = %s order by queue_order",
            (plan_row[0],),
        ).fetchall()

        sessions = []
        cap = 0
        for session_id, template in session_rows:
            items = [
                {"pattern": r[0], "exercise_id": r[1], "sets": r[2]}
                for r in conn.execute(
                    "select e.pattern, i.exercise_id, i.sets from plan_items i "
                    "join exercises e on e.id = i.exercise_id "
                    "where i.plan_session_id = %s order by i.position",
                    (session_id,),
                ).fetchall()
            ]
            cap = max(cap, sum(i["sets"] for i in items))
            sessions.append({"id": str(session_id), "template": template, "items": items})

    warnings = plan_row[3]
    if isinstance(warnings, str):
        warnings = json.loads(warnings)
    return {
        "id": str(plan_row[0]),
        "rule_version": plan_row[1],
        "status": plan_row[2],
        "sessions": sessions,
        "warnings": warnings,
    }


def _resolve_step(exercise_id: str, equipment: str, custom_steps: dict) -> float:
    if exercise_id in custom_steps:
        raw = custom_steps[exercise_id]
        try:
            value = float(raw)
        except (TypeError, ValueError):
            value = 0.0
        if not isinstance(raw, bool) and math.isfinite(value) and value > 0:
            return value
    return DEFAULT_LOAD_STEPS.get(equipment.strip().lower(), 0.0)


@router.post("/plans/reorganize")
def reorganize_plan(
    payload: ReorganizeIn,
    user_id: CurrentUser,
    request: Request,
    _gate: None = Depends(plan_gate),  # noqa: B008
    _health: None = Depends(health_data_gate),  # noqa: B008
) -> dict[str, object]:
    """API-15 (FR-010, FR-115, TC-010): reorganize active plan after gap or day change."""
    with user_transaction(database_url(request), user_id) as conn:
        # Lock the profile row so concurrent reorganize/create calls serialize
        # cleanly instead of racing on one_active_plan.
        profile = conn.execute(
            "select goal, experience_months, training_days, session_minutes, "
            "       equipment, load_steps "
            "from profiles where user_id = %s for update",
            (user_id,),
        ).fetchone()
        if profile is None:
            raise ApiError(404, NOT_FOUND, "Profil belum diisi.", None)

        old_plan = conn.execute(
            "select id, warnings from plans where user_id = %s and status = 'aktif'",
            (user_id,),
        ).fetchone()
        if old_plan is None:
            raise ApiError(404, NOT_FOUND, "Belum ada rencana aktif.", None)

        goal, experience, current_days, minutes, equip_list, raw_steps = profile
        custom_steps = (
            raw_steps if isinstance(raw_steps, dict) else json.loads(raw_steps or "{}")
        )
        new_days = (
            payload.training_days
            if payload.training_days is not None
            else sorted(current_days)
        )
        if payload.training_days is not None:
            conn.execute(
                "update profiles set training_days = %s, updated_at = now() where user_id = %s",
                (new_days, user_id),
            )

        last_row = conn.execute(
            "select max(performed_at) from workout_sessions where user_id = %s",
            (user_id,),
        ).fetchone()
        gap_days = (
            max(
                0,
                (rescreening.today_utc() - last_row[0].astimezone(dt.timezone.utc).date()).days,
            )
            if last_row and last_row[0] is not None
            else 0
        )
        volume_reset = gap_days >= 28
        base_sets, max_sets, weekly = _set_bounds(goal, int(experience))
        arm_row = conn.execute(
            "select arm from research_enrollments "
            "where user_id = %s and withdrawn_at is null",
            (user_id,),
        ).fetchone()
        arm = arm_row[0] if arm_row else None
        weekly = apply_arm_to_weekly_sets(arm, base_sets=base_sets, adaptive_sets=weekly)

        # Load old sessions/items before archiving (old plan stays archived per FR-116).
        old_sessions = conn.execute(
            "select id, queue_order, template from plan_sessions "
            "where plan_id = %s order by queue_order",
            (old_plan[0],),
        ).fetchall()
        session_items_map: dict[uuid.UUID, list] = {}
        prior_loads: dict[str, tuple[float, str]] = {}
        for old_sid, _order, _template in old_sessions:
            rows = conn.execute(
                "select i.position, i.exercise_id, i.sets, i.rep_low, i.rep_high, "
                "       i.rir_min, i.rest_seconds, i.load_kg, e.equipment, e.pattern "
                "from plan_items i "
                "join exercises e on e.id = i.exercise_id "
                "where i.plan_session_id = %s order by i.position",
                (old_sid,),
            ).fetchall()
            session_items_map[old_sid] = rows
            for _pos, ex_id, _s, _rl, _rh, _rir, _rs, load_kg, equip, _pat in rows:
                if load_kg is not None and ex_id not in prior_loads:
                    prior_loads[ex_id] = (float(load_kg), equip)

        day_count_changed = len(new_days) != len(current_days)
        old_warnings = old_plan[1]
        if isinstance(old_warnings, str):
            old_warnings = json.loads(old_warnings)

        # If day count changed, rebuild the split so profile schedule & plan match.
        rebuilt = None
        rebuilt_catalog: dict[str, str] = {}
        if day_count_changed:
            pain_rows = conn.execute(
                "select area from injuries where user_id = %s and status = 'nyeri'",
                (user_id,),
            ).fetchall()
            equipment = {str(e).strip().lower() for e in (equip_list or [])}
            active_pain = {str(r[0]).strip().lower() for r in pain_rows}
            has_catalog, rebuilt_catalog = _catalog(
                conn,
                equipment=equipment,
                experience_months=int(experience),
                active_pain=active_pain,
            )
            rest = _rest_seconds(goal, int(experience))
            rebuilt = engine_plan(len(new_days), minutes, rest, base_sets, max_sets, weekly)
            missing = sorted({
                pattern
                for _, exercises in rebuilt["sessions"]
                for pattern, _ in exercises
                if pattern not in rebuilt_catalog
            })
            if has_catalog and missing:
                raise ApiError(
                    422,
                    NO_FEASIBLE_PLAN,
                    f"Belum ada gerakan yang lolos filter untuk pola: {', '.join(missing)}.",
                    None,
                )

        conn.execute(
            "update plans set status = 'arsip' where id = %s",
            (old_plan[0],),
        )
        new_warnings = rebuilt["warnings"] if rebuilt is not None else old_warnings
        new_plan_row = conn.execute(
            "insert into plans (id, user_id, rule_version, status, warnings) "
            "values (%s, %s, %s, 'aktif', %s) returning id, rule_version, status",
            (uuid.uuid4(), user_id, RULE_VERSION, json.dumps(new_warnings)),
        ).fetchone()

        sessions = []
        if rebuilt is not None:
            rest = _rest_seconds(goal, int(experience))
            for order, (template, exercises) in enumerate(rebuilt["sessions"]):
                new_sid = uuid.uuid4()
                conn.execute(
                    "insert into plan_sessions (id, plan_id, queue_order, template) "
                    "values (%s, %s, %s, %s)",
                    (new_sid, new_plan_row[0], order, template),
                )
                items = []
                for pos, (pattern, sets) in enumerate(exercises):
                    new_sets = base_sets if volume_reset else sets
                    ex_id = rebuilt_catalog.get(pattern)
                    new_load: float | None = None
                    if ex_id is not None:
                        if ex_id in prior_loads:
                            raw_load, equip = prior_loads[ex_id]
                            step = _resolve_step(ex_id, equip, custom_steps)
                            new_load = (
                                load_after_gap(raw_load, step, gap_days)
                                if step > 0
                                else raw_load
                            )
                        conn.execute(
                            "insert into plan_items (id, plan_session_id, position, exercise_id, "
                            "sets, rep_low, rep_high, rir_min, rest_seconds, load_kg) "
                            "values (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
                            (
                                uuid.uuid4(), new_sid, pos, ex_id, new_sets,
                                _rep_low(goal, pattern), _rep_high(goal, pattern),
                                _rir_min(int(experience)), rest, new_load,
                            ),
                        )
                    items.append({
                        "pattern": pattern,
                        "exercise_id": ex_id,
                        "sets": new_sets,
                        "load_kg": new_load,
                    })
                sessions.append({"id": str(new_sid), "template": template, "items": items})
        else:
            for old_sid, order, template in old_sessions:
                new_sid = uuid.uuid4()
                conn.execute(
                    "insert into plan_sessions (id, plan_id, queue_order, template) "
                    "values (%s, %s, %s, %s)",
                    (new_sid, new_plan_row[0], order, template),
                )
                items = []
                for (
                    pos, ex_id, sets, rep_low, rep_high, rir_min, rest_s, load_kg, equip, pattern
                ) in session_items_map[old_sid]:
                    new_sets = base_sets if volume_reset else sets
                    new_load = None
                    if load_kg is not None:
                        raw_load = float(load_kg)
                        step = _resolve_step(ex_id, equip, custom_steps)
                        new_load = (
                            load_after_gap(raw_load, step, gap_days)
                            if step > 0
                            else raw_load
                        )
                    conn.execute(
                        "insert into plan_items (id, plan_session_id, position, exercise_id, "
                        "sets, rep_low, rep_high, rir_min, rest_seconds, load_kg) "
                        "values (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
                        (uuid.uuid4(), new_sid, pos, ex_id, new_sets, rep_low, rep_high,
                         rir_min, rest_s, new_load),
                    )
                    items.append({
                        "pattern": pattern,
                        "exercise_id": ex_id,
                        "sets": new_sets,
                        "load_kg": new_load,
                    })
                sessions.append({"id": str(new_sid), "template": template, "items": items})

        conn.commit()

    return {
        "id": str(new_plan_row[0]),
        "rule_version": new_plan_row[1],
        "status": new_plan_row[2],
        "gap_days": gap_days,
        "volume_reset": volume_reset,
        "training_days": new_days,
        "sessions": sessions,
        "warnings": new_warnings,
    }


__all__ = ["router", "capacity"]
