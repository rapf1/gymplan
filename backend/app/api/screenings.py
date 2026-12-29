"""Screening endpoints (API-03, API-04) and the plan gate (TC-002)."""

from __future__ import annotations

import datetime as dt
import json
import uuid

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, ConfigDict, field_validator

from app.api.consents import CurrentUser, database_url
from app.api.consents import health_gate as health_gate_dep
from app.db.session import user_transaction
from app.domain.rescreening import clearance_is_active, expiry_for, today_utc
from app.domain.screening import ANSWERS, QUESTIONS, evaluate, is_clearable
from app.errors import INVALID_FIELD, NOT_FOUND, STATUS_BLOCKED, ApiError

router = APIRouter()


class ScreeningIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    answers: dict[str, str]

    @field_validator("answers")
    @classmethod
    def _complete(cls, value: dict[str, str]) -> dict[str, str]:
        missing = [q for q in QUESTIONS if q not in value]
        if missing:
            raise ValueError(f"jawaban belum lengkap: {', '.join(missing)}")
        unknown = [q for q in value if q not in QUESTIONS]
        if unknown:
            raise ValueError(f"pertanyaan tidak dikenal: {', '.join(unknown)}")
        bad = [q for q, a in value.items() if a not in ANSWERS]
        if bad:
            raise ValueError(f"nilai jawaban tidak sah: {', '.join(bad)}")
        return value


class ClearanceIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    screening_id: uuid.UUID
    cleared_on: dt.date

    @field_validator("cleared_on")
    @classmethod
    def _not_future(cls, value: dt.date) -> dt.date:
        if value > today_utc():
            raise ValueError("tanggal izin tidak boleh di masa depan")
        return value


def _latest(conn, user_id: uuid.UUID):
    return conn.execute(
        "select s.id, s.answers, s.training_status, s.nutrition_status, "
        "       c.cleared_on "
        "from screenings s "
        "left join lateral (select cleared_on from clearances "
        "                   where screening_id = s.id "
        "                   order by cleared_on desc limit 1) c on true "
        "where s.user_id = %s order by s.created_at desc, s.id desc limit 1",
        (user_id,),
    ).fetchone()


def _effective_training_status(row) -> str:
    """SAFE-003: an expired clearance no longer opens the hold.

    The stored status is not rewritten on expiry; it is recomputed on read, so
    a stale row cannot keep granting access just because no nightly job ran.
    """
    status = row[2]
    cleared_on = row[4]
    if status != "aktif" or cleared_on is None:
        return status
    if not clearance_is_active(cleared_on, today_utc()):
        return "ditahan"
    return status


def _as_dict(row) -> dict[str, object]:
    return {
        "id": str(row[0]),
        "training_status": _effective_training_status(row),
        "nutrition_status": row[3],
    }


@router.post("/screenings", status_code=201)
def create_screening(
    payload: ScreeningIn,
    user_id: CurrentUser,
    request: Request,
    _consent: None = Depends(health_gate_dep),  # noqa: B008
) -> dict[str, object]:
    training, nutrition, referral = evaluate(payload.answers)
    with user_transaction(database_url(request), user_id) as conn:
        row = conn.execute(
            "insert into screenings (id, user_id, answers, training_status, nutrition_status) "
            "values (%s, %s, %s, %s, %s) "
            "returning id, training_status, nutrition_status",
            (uuid.uuid4(), user_id, json.dumps(payload.answers), training, nutrition),
        ).fetchone()
        conn.commit()
    return {
        "id": str(row[0]),
        "training_status": row[1],
        "nutrition_status": row[2],
        "referral": referral,
    }


@router.get("/screenings/current")
def current_screening(user_id: CurrentUser, request: Request) -> dict[str, object]:
    with user_transaction(database_url(request), user_id) as conn:
        row = _latest(conn, user_id)
    if row is None:
        raise ApiError(404, NOT_FOUND, "Belum ada skrining.", None)
    return _as_dict(row)


@router.post("/clearances", status_code=201)
def create_clearance(
    payload: ClearanceIn, user_id: CurrentUser, request: Request
) -> dict[str, object]:
    with user_transaction(database_url(request), user_id) as conn:
        row = conn.execute(
            "select s.id, s.answers, s.training_status, s.nutrition_status "
            "from screenings s where s.id = %s and s.user_id = %s",
            (payload.screening_id, user_id),
        ).fetchone()
        if row is None:
            # Someone else's screening and a missing one are indistinguishable
            # on purpose: NFR-008 must not leak existence.
            raise ApiError(404, NOT_FOUND, "Skrining tidak ditemukan.", "screening_id")

        answers = row[1] if isinstance(row[1], dict) else json.loads(row[1])
        if not is_clearable(row[2], answers):
            # SAFE-003 opens a *hold* only; a stop (Q5) cannot be cleared, and
            # nutrition status is never restored by a clearance.
            raise ApiError(
                400,
                INVALID_FIELD,
                "Status ini tidak bisa dibuka dengan izin tenaga kesehatan.",
                "screening_id",
            )

        expires = expiry_for(payload.cleared_on)
        conn.execute(
            "insert into clearances (id, screening_id, cleared_on, expires_on) "
            "values (%s, %s, %s, %s)",
            (uuid.uuid4(), payload.screening_id, payload.cleared_on, expires),
        )
        conn.execute(
            "update screenings set training_status = 'aktif' where id = %s",
            (payload.screening_id,),
        )
        conn.commit()

    return {
        "training_status": "aktif",
        "nutrition_status": row[3],
        "expires_on": expires.isoformat(),
    }


def plan_gate(request: Request, user_id: CurrentUser) -> None:
    """TC-002: a held or stopped screening blocks plan creation (403)."""
    with user_transaction(database_url(request), user_id) as conn:
        row = _latest(conn, user_id)
    if row is None:
        raise ApiError(403, STATUS_BLOCKED, "Skrining belum selesai.", None)
    if _effective_training_status(row) != "aktif":
        raise ApiError(403, STATUS_BLOCKED, "Rencana latihan ditahan dulu.", None)


@router.post("/plans", status_code=201)
def create_plan(
    user_id: CurrentUser,
    request: Request,
    _gate: None = Depends(plan_gate),  # noqa: B008
) -> dict[str, object]:
    """API-06.

    T-021 builds the plan body; for now the endpoint exists so the TC-002
    access rule (403 on a held screening) is enforced at the real URL instead
    of only in a test double.
    """
    raise ApiError(
        422, "NO_FEASIBLE_PLAN", "Penyusun rencana latihan belum tersedia.", None
    )
