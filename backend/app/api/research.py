"""Research enrollment, withdrawal, and adverse events (PRD L, ETH-001..005)."""

from __future__ import annotations

import datetime as dt
import os
import secrets
import uuid
from typing import Literal

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.api.consents import CurrentUser, database_url
from app.api.gates import health_data_gate
from app.api.nutrition import _average_weight
from app.db.session import user_transaction
from app.domain.research import generate_block_arm, make_stratum, make_study_code
from app.domain.screening import QUESTIONS, is_positive
from app.errors import INVALID_FIELD, NOT_FOUND, STATUS_BLOCKED, ApiError

router = APIRouter()

Severity = Literal["ringan", "sedang", "serius"]
Related = Literal["ya", "tidak", "belum_dinilai"]


class AdverseEventIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    occurred_at: dt.datetime
    severity: Severity
    related: Related
    note: str = Field(min_length=3, max_length=1000)

    @field_validator("occurred_at")
    @classmethod
    def _require_tz(cls, value: dt.datetime) -> dt.datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("occurred_at wajib menyertakan zona waktu")
        return value

    @field_validator("note")
    @classmethod
    def _clean_note(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("catatan kejadian wajib diisi")
        return cleaned


_EPHEMERAL_STUDY_SEED = secrets.token_hex(16)


def _study_seed() -> str:
    return os.environ.get("RESEARCH_RANDOMIZATION_SEED") or _EPHEMERAL_STUDY_SEED


@router.post("/research/enroll", status_code=201)
def enroll_research(
    user_id: CurrentUser,
    request: Request,
    response: Response,
    _health: None = Depends(health_data_gate),  # noqa: B008
) -> dict[str, object]:
    """Enroll an eligible participant with active separate research consent (ETH-002/004)."""
    with user_transaction(database_url(request), user_id) as conn:
        # ETH-002: latest 'research' consent must be active (not withdrawn).
        consent = conn.execute(
            "select withdrawn_at from consents "
            "where user_id = %s and purpose = 'research' "
            "order by granted_at desc, id desc limit 1",
            (user_id,),
        ).fetchone()
        if consent is None or consent[0] is not None:
            raise ApiError(
                403, STATUS_BLOCKED, "Persetujuan riset terpisah diperlukan (ETH-002).", None
            )

        existing = conn.execute(
            "select study_code, arm, stratum, enrolled_at, withdrawn_at "
            "from research_enrollments where user_id = %s",
            (user_id,),
        ).fetchone()
        if existing is not None:
            response.status_code = 200
            return {
                "study_code": existing[0],
                "arm": existing[1],
                "stratum": existing[2],
                "enrolled_at": existing[3].isoformat(),
                "withdrawn_at": existing[4].isoformat() if existing[4] else None,
            }

        screening = conn.execute(
            "select answers, training_status, nutrition_status "
            "from screenings where user_id = %s "
            "order by created_at desc, id desc limit 1",
            (user_id,),
        ).fetchone()
        if screening is None or screening[1] != "aktif" or screening[2] != "target":
            raise ApiError(
                403, STATUS_BLOCKED, "Status latihan dan gizi belum memenuhi syarat riset.", None
            )
        answers = screening[0] or {}
        if any(is_positive(str(answers.get(q, "tidak"))) for q in QUESTIONS):
            # PRD L3 exclusion: positive Q1-Q10 excluded even if cleared.
            raise ApiError(
                403, STATUS_BLOCKED, "Peserta dengan jawaban positif Q1-Q10 dikecualikan.", None
            )

        profile = conn.execute(
            "select sex_bmr, height_cm, onboarding_weight_kg, experience_months "
            "from profiles where user_id = %s",
            (user_id,),
        ).fetchone()
        if profile is None:
            raise ApiError(404, NOT_FOUND, "Profil belum diisi.", None)
        sex, height_cm, onboarding_weight, exp_months = profile
        if height_cm is None or onboarding_weight is None:
            raise ApiError(
                400,
                INVALID_FIELD,
                "Tinggi dan berat badan wajib diisi untuk evaluasi kelayakan riset.",
                "height_cm" if height_cm is None else "weight_kg",
            )
        weight = _average_weight(conn, user_id, float(onboarding_weight))
        bmi = weight / ((height_cm / 100) ** 2)
        if bmi < 18.5:
            raise ApiError(
                403, STATUS_BLOCKED, "IMT di bawah 18,5 dikecualikan dari studi (PRD L3).", None
            )

        stratum = make_stratum(sex, int(exp_months))
        # Atomic sequential position per stratum via SECURITY DEFINER counter
        # so 1:1 block balance holds even under RLS isolation (PRD L3).
        seed = _study_seed()
        pos = int(
            conn.execute("select next_research_position(%s)", (stratum,)).fetchone()[0]
        )
        arm = generate_block_arm(stratum=stratum, position=pos, seed=seed, block_size=4)
        study_code = make_study_code()

        row = conn.execute(
            "insert into research_enrollments "
            "(user_id, study_code, arm, stratum, enrolled_at) "
            "values (%s, %s, %s, %s, now()) "
            "returning study_code, arm, stratum, enrolled_at, withdrawn_at",
            (user_id, study_code, arm, stratum),
        ).fetchone()
        conn.commit()

    return {
        "study_code": row[0],
        "arm": row[1],
        "stratum": row[2],
        "enrolled_at": row[3].isoformat(),
        "withdrawn_at": row[4].isoformat() if row[4] else None,
    }


@router.post("/research/withdraw")
def withdraw_research(
    user_id: CurrentUser,
    request: Request,
) -> dict[str, object]:
    """ETH-003: leave the study at any time without losing core service access.

    Intentionally NOT gated on health_data_gate so participants can always
    withdraw even after revoking health consent or aging past 60.
    """
    with user_transaction(database_url(request), user_id) as conn:
        row = conn.execute(
            "update research_enrollments "
            "set withdrawn_at = coalesce(withdrawn_at, now()) "
            "where user_id = %s "
            "returning study_code, arm, stratum, enrolled_at, withdrawn_at",
            (user_id,),
        ).fetchone()
        if row is None:
            raise ApiError(404, NOT_FOUND, "Belum terdaftar dalam studi riset.", None)
        conn.commit()
    return {
        "study_code": row[0],
        "arm": row[1],
        "stratum": row[2],
        "enrolled_at": row[3].isoformat(),
        "withdrawn_at": row[4].isoformat() if row[4] else None,
    }


@router.post("/research/adverse-events", status_code=201)
def report_adverse_event(
    payload: AdverseEventIn,
    user_id: CurrentUser,
    request: Request,
) -> dict[str, object]:
    """ETH-005: record adverse event; serious app-related AE pauses study.

    Intentionally exempt from health_data_gate so safety events can always be
    reported even if consent was withdrawn or the user aged past 60.
    """
    study_paused = payload.severity == "serius" and payload.related == "ya"
    ae_id = uuid.uuid4()
    with user_transaction(database_url(request), user_id) as conn:
        row = conn.execute(
            "insert into adverse_events (id, user_id, occurred_at, severity, related, note) "
            "values (%s, %s, %s, %s, %s, %s) "
            "returning id, occurred_at, severity, related, note",
            (
                ae_id,
                user_id,
                payload.occurred_at,
                payload.severity,
                payload.related,
                payload.note,
            ),
        ).fetchone()
        if study_paused:
            conn.execute(
                "update research_enrollments "
                "set withdrawn_at = coalesce(withdrawn_at, now()) "
                "where user_id = %s",
                (user_id,),
            )
        conn.commit()

    return {
        "id": str(row[0]),
        "occurred_at": row[1].isoformat(),
        "severity": row[2],
        "related": row[3],
        "note": row[4],
        "study_paused": study_paused,
    }
