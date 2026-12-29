"""Privacy rights endpoints: account deletion, JSON export, consent withdrawal, objections.

Covers API-18 (FR-013, PDP-005..007, TC-013), API-19 (FR-014, TC-014),
PDP-013 (withdraw consent), and PDP-014 (objections to automated processing).
"""

from __future__ import annotations

import datetime as dt
import uuid
from decimal import Decimal
from typing import Any

from fastapi import APIRouter, Request
from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.api.consents import CurrentUser, database_url
from app.db.session import user_transaction
from app.errors import INVALID_FIELD, NOT_FOUND, ApiError

router = APIRouter()


class DeleteAccountIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    confirm: bool


class ObjectionIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    subject: str = Field(min_length=3, max_length=120)
    reason: str = Field(min_length=5, max_length=1000)

    @field_validator("subject", "reason")
    @classmethod
    def _strip_non_empty(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("kolom tidak boleh kosong")
        return cleaned


def _json_safe(value: Any) -> Any:
    if isinstance(value, (uuid.UUID,)):
        return str(value)
    if isinstance(value, (dt.datetime, dt.date)):
        return value.isoformat()
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, list):
        return [_json_safe(v) for v in value]
    if isinstance(value, dict):
        return {k: _json_safe(v) for k, v in value.items()}
    return value


def _fetch_all_dicts(conn, query: str, params: tuple[Any, ...] = ()) -> list[dict[str, Any]]:
    cur = conn.execute(query, params)
    cols = [d.name for d in (cur.description or ())]
    return [
        {col: _json_safe(val) for col, val in zip(cols, row, strict=True)}
        for row in cur.fetchall()
    ]


@router.delete("/account", status_code=202)
def delete_account(
    payload: DeleteAccountIn,
    user_id: CurrentUser,
    request: Request,
) -> dict[str, str]:
    """API-18 (FR-013, PDP-005..007): delete user account and record minimal tombstone.

    Exempt from health_data_gate so any authenticated user can always exercise
    their statutory right to erasure even after withdrawing consent.
    """
    if not payload.confirm:
        raise ApiError(
            400,
            INVALID_FIELD,
            "Konfirmasi penghapusan akun wajib bernilai true.",
            "confirm",
        )

    with user_transaction(database_url(request), user_id) as conn:
        # Record ID-only tombstone via SECURITY DEFINER (checks app_current_user()).
        conn.execute("select record_account_deletion(%s)", (user_id,))
        # Cascades to all owned and child user tables under RLS.
        conn.execute("delete from users where id = %s", (user_id,))
        conn.commit()

    return {
        "status": "deleted",
        "message": (
            "Akun dan data aktif Anda dihapus. Cadangan sistem kedaluwarsa dalam "
            "7 hari (PDP-006)."
        ),
    }


@router.get("/export")
def export_data(
    user_id: CurrentUser,
    request: Request,
) -> dict[str, Any]:
    """API-19 (FR-014, PDP-013, TC-014): export authenticated owner's data as JSON.

    Exempt from health_data_gate so a user who withdrew consent can still
    export data already stored about them. RLS enforces strict owner isolation.
    """
    with user_transaction(database_url(request), user_id) as conn:
        users = _fetch_all_dicts(
            conn, "select id, birth_date, role, created_at from users where id = %s", (user_id,)
        )
        profiles = _fetch_all_dicts(conn, "select * from profiles where user_id = %s", (user_id,))
        data = {
            "exported_at": dt.datetime.now(dt.timezone.utc).isoformat(),
            "user": users[0] if users else None,
            "consents": _fetch_all_dicts(
                conn, "select * from consents where user_id = %s order by granted_at", (user_id,)
            ),
            "screenings": _fetch_all_dicts(
                conn, "select * from screenings where user_id = %s order by created_at", (user_id,)
            ),
            "clearances": _fetch_all_dicts(conn, "select * from clearances order by cleared_on"),
            "profile": profiles[0] if profiles else None,
            "injuries": _fetch_all_dicts(
                conn, "select * from injuries where user_id = %s order by area", (user_id,)
            ),
            "plans": _fetch_all_dicts(
                conn, "select * from plans where user_id = %s order by created_at", (user_id,)
            ),
            "plan_sessions": _fetch_all_dicts(
                conn, "select * from plan_sessions order by queue_order"
            ),
            "plan_items": _fetch_all_dicts(conn, "select * from plan_items order by position"),
            "workout_sessions": _fetch_all_dicts(
                conn,
                "select * from workout_sessions where user_id = %s order by performed_at",
                (user_id,),
            ),
            "workout_logs": _fetch_all_dicts(
                conn, "select * from workout_logs order by set_no"
            ),
            "body_metrics": _fetch_all_dicts(
                conn,
                "select * from body_metrics where user_id = %s order by measured_on",
                (user_id,),
            ),
            "nutrition_targets": _fetch_all_dicts(
                conn,
                "select * from nutrition_targets where user_id = %s order by valid_from",
                (user_id,),
            ),
            "adherence_reports": _fetch_all_dicts(
                conn,
                "select * from adherence_reports where user_id = %s order by day",
                (user_id,),
            ),
            "meal_plans": _fetch_all_dicts(
                conn, "select * from meal_plans where user_id = %s order by day", (user_id,)
            ),
            "meal_plan_items": _fetch_all_dicts(
                conn, "select * from meal_plan_items order by meal_no, food_id"
            ),
            "objections": _fetch_all_dicts(
                conn, "select * from objections where user_id = %s order by created_at", (user_id,)
            ),
            "research_enrollments": _fetch_all_dicts(
                conn, "select * from research_enrollments where user_id = %s", (user_id,)
            ),
            "adverse_events": _fetch_all_dicts(
                conn,
                "select * from adverse_events where user_id = %s order by occurred_at",
                (user_id,),
            ),
            "symptom_reports": _fetch_all_dicts(
                conn,
                "select * from symptom_reports where user_id = %s order by created_at",
                (user_id,),
            ),
        }
    return data


@router.post("/consents/{consent_id}/withdraw")
def withdraw_consent(
    consent_id: uuid.UUID,
    user_id: CurrentUser,
    request: Request,
) -> dict[str, Any]:
    """PDP-013: withdraw an owned consent record (idempotent)."""
    with user_transaction(database_url(request), user_id) as conn:
        row = conn.execute(
            "update consents "
            "set withdrawn_at = coalesce(withdrawn_at, now()) "
            "where id = %s and user_id = %s "
            "returning id, purpose, doc_version, granted_at, withdrawn_at",
            (consent_id, user_id),
        ).fetchone()
        if row is None:
            raise ApiError(404, NOT_FOUND, "Persetujuan tidak ditemukan.", None)
        conn.commit()
    return {
        "id": str(row[0]),
        "purpose": row[1],
        "doc_version": row[2],
        "granted_at": row[3].isoformat(),
        "withdrawn_at": row[4].isoformat() if row[4] else None,
    }


@router.post("/objections", status_code=201)
def create_objection(
    payload: ObjectionIn,
    user_id: CurrentUser,
    request: Request,
) -> dict[str, Any]:
    """PDP-014 (PP 33/2026): record an objection to automated processing."""
    obj_id = uuid.uuid4()
    with user_transaction(database_url(request), user_id) as conn:
        row = conn.execute(
            "insert into objections (id, user_id, subject, reason) "
            "values (%s, %s, %s, %s) "
            "returning id, subject, reason, status, created_at",
            (obj_id, user_id, payload.subject, payload.reason),
        ).fetchone()
        conn.commit()
    return {
        "id": str(row[0]),
        "subject": row[1],
        "reason": row[2],
        "status": row[3],
        "created_at": row[4].isoformat(),
    }


@router.get("/objections")
def list_objections(
    user_id: CurrentUser,
    request: Request,
) -> dict[str, Any]:
    """PDP-014: list only the authenticated user's own objections."""
    with user_transaction(database_url(request), user_id) as conn:
        rows = conn.execute(
            "select id, subject, reason, status, created_at from objections "
            "where user_id = %s order by created_at desc",
            (user_id,),
        ).fetchall()
    return {
        "items": [
            {
                "id": str(r[0]),
                "subject": r[1],
                "reason": r[2],
                "status": r[3],
                "created_at": r[4].isoformat(),
            }
            for r in rows
        ]
    }
