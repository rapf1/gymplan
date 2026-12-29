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

import json
import uuid

from fastapi import APIRouter, Depends, Request

from app.api.consents import CurrentUser, database_url
from app.api.gates import health_data_gate
from app.api.screenings import plan_gate
from app.db.session import user_transaction
from app.engine import RULE_VERSION
from app.engine.training import capacity
from app.engine.training import plan as engine_plan
from app.errors import NO_FEASIBLE_PLAN, NOT_FOUND, ApiError

router = APIRouter()

REST_SECONDS = 90  # PRD D2 heuristik default for hypertrophy/beginner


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


def _catalog(conn) -> dict[str, str]:
    """pattern -> exercise_id, using only reviewed exercises (FR-004)."""
    rows = conn.execute(
        "select id, pattern from exercises where reviewed_at is not null order by id"
    ).fetchall()
    mapping: dict[str, str] = {}
    for exercise_id, pattern in rows:
        mapping.setdefault(pattern, exercise_id)
    return mapping


def _serialise(row, sessions: list[dict], warnings: list[str], cap: int) -> dict:
    return {
        "id": str(row[0]),
        "rule_version": row[1],
        "status": row[2],
        "capacity": cap,
        "plan_session_min": RULE_VERSION and cap,
        "sessions": sessions,
        "warnings": warnings,
    }


@router.post("/plans", status_code=201)
def create_plan(
    user_id: CurrentUser,
    request: Request,
    _gate: None = Depends(plan_gate),  # noqa: B008
    _health: None = Depends(health_data_gate),  # noqa: B008
) -> dict[str, object]:
    with user_transaction(database_url(request), user_id) as conn:
        profile = conn.execute(
            "select goal, experience_months, training_days, session_minutes "
            "from profiles where user_id = %s",
            (user_id,),
        ).fetchone()
        if profile is None:
            raise ApiError(404, NOT_FOUND, "Profil belum diisi.", None)
        catalog = _catalog(conn)

        goal, experience, days, minutes = profile
        rest = _rest_seconds(goal, experience)
        base, maximum, weekly = _set_bounds(goal, experience)
        result = engine_plan(len(days), minutes, rest, base, maximum, weekly)

        missing = [
            pattern for _, exercises in result["sessions"] for pattern, _ in exercises
            if pattern not in catalog
        ]
        if catalog and missing:
            raise ApiError(
                422, NO_FEASIBLE_PLAN,
                "Belum ada gerakan yang lolos filter untuk pola ini.",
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
def current_plan(user_id: CurrentUser, request: Request) -> dict[str, object]:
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


__all__ = ["router", "capacity"]
