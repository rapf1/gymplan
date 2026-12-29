"""Offline-capable workout log sync endpoint (API-11, FR-006, FR-117, TC-006).

Idempotency contract:
* ``workout_sessions`` deduplicates atomically on ``(user_id, client_id)``.
* ``workout_logs`` deduplicates atomically on ``(workout_session_id, client_id)``.
* ``accepted`` and ``duplicates`` count **sets** (``workout_logs`` rows), which
  matches PRD's 1-session/1-set example and stays unambiguous on partial retries.
* Reusing a set ``client_id`` with a different payload never overwrites the
  stored row (PRD I6 append-only) and reports ``IDEMPOTENCY_KEY_REUSED``.
"""

from __future__ import annotations

import datetime as dt
import uuid
from decimal import Decimal

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.api.consents import CurrentUser, database_url
from app.api.gates import health_data_gate
from app.db.session import user_transaction

router = APIRouter()

MAX_SESSIONS_PER_SYNC = 100
MAX_SETS_PER_SESSION = 200


class SetLogIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    client_id: uuid.UUID
    exercise_id: str = Field(min_length=1, max_length=128)
    set_no: int = Field(ge=1, le=100)
    load_kg: float = Field(ge=0.0, le=500.0, allow_inf_nan=False)  # FR-117
    reps: int = Field(ge=1, le=100)  # FR-117
    rir: int = Field(ge=0, le=10)  # FR-117

    @field_validator("load_kg")
    @classmethod
    def _one_decimal(cls, value: float) -> float:
        if round(value, 1) != value:
            raise ValueError("beban harus satu angka di belakang koma")
        return value


class SessionLogIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    client_id: uuid.UUID
    plan_session_id: uuid.UUID | None = None
    performed_at: dt.datetime
    stop_reason: str | None = Field(default=None, max_length=120)
    sets: list[SetLogIn] = Field(max_length=MAX_SETS_PER_SESSION)

    @field_validator("performed_at")
    @classmethod
    def _require_timezone(cls, value: dt.datetime) -> dt.datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("performed_at wajib menyertakan zona waktu")
        return value


class SyncIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    sessions: list[SessionLogIn] = Field(max_length=MAX_SESSIONS_PER_SYNC)


@router.post("/logs/sync")
def sync_logs(
    payload: SyncIn,
    user_id: CurrentUser,
    request: Request,
    _health: None = Depends(health_data_gate),  # noqa: B008
) -> dict[str, object]:
    accepted = 0
    duplicates = 0
    errors: list[dict[str, str]] = []

    with user_transaction(database_url(request), user_id) as conn:
        for session in payload.sessions:
            if session.plan_session_id is not None:
                owns = conn.execute(
                    "select 1 from plan_sessions where id = %s",
                    (session.plan_session_id,),
                ).fetchone()
                if owns is None:
                    errors.append({
                        "client_id": str(session.client_id),
                        "code": "INVALID_PLAN_SESSION",
                        "message": "Sesi rencana tidak ditemukan.",
                    })
                    continue

            inserted_session = conn.execute(
                "insert into workout_sessions "
                "(id, user_id, plan_session_id, client_id, performed_at, stop_reason) "
                "values (%s, %s, %s, %s, %s, %s) "
                "on conflict (user_id, client_id) do nothing "
                "returning id",
                (
                    uuid.uuid4(),
                    user_id,
                    session.plan_session_id,
                    session.client_id,
                    session.performed_at,
                    session.stop_reason,
                ),
            ).fetchone()
            if inserted_session is not None:
                session_id = inserted_session[0]
            else:
                session_id = conn.execute(
                    "select id from workout_sessions where user_id = %s and client_id = %s",
                    (user_id, session.client_id),
                ).fetchone()[0]

            for s in session.sets:
                ex_exists = conn.execute(
                    "select 1 from exercises where id = %s", (s.exercise_id,)
                ).fetchone()
                if ex_exists is None:
                    errors.append({
                        "client_id": str(s.client_id),
                        "code": "UNKNOWN_EXERCISE",
                        "message": "Gerakan tidak ditemukan.",
                    })
                    continue

                inserted_set = conn.execute(
                    "insert into workout_logs "
                    "(id, workout_session_id, client_id, exercise_id, set_no, load_kg, reps, rir) "
                    "values (%s, %s, %s, %s, %s, %s, %s, %s) "
                    "on conflict (workout_session_id, client_id) do nothing "
                    "returning id",
                    (
                        uuid.uuid4(),
                        session_id,
                        s.client_id,
                        s.exercise_id,
                        s.set_no,
                        s.load_kg,
                        s.reps,
                        s.rir,
                    ),
                ).fetchone()
                if inserted_set is not None:
                    accepted += 1
                    continue

                existing = conn.execute(
                    "select exercise_id, set_no, load_kg, reps, rir "
                    "from workout_logs "
                    "where workout_session_id = %s and client_id = %s",
                    (session_id, s.client_id),
                ).fetchone()
                expected = (
                    s.exercise_id,
                    s.set_no,
                    Decimal(f"{s.load_kg:.1f}"),
                    s.reps,
                    s.rir,
                )
                if existing == expected:
                    duplicates += 1
                else:
                    errors.append({
                        "client_id": str(s.client_id),
                        "code": "IDEMPOTENCY_KEY_REUSED",
                        "message": "client_id sudah dipakai untuk isi set yang berbeda.",
                    })

        conn.commit()

    return {
        "accepted": accepted,
        "duplicates": duplicates,
        "errors": errors,
    }
