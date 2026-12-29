"""Symptom & joint pain reporting endpoint (API-20, SAFE-011, SAFE-012, SAFE-015)."""

from __future__ import annotations

import json
import uuid
from typing import Literal

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.api.consents import CurrentUser, database_url
from app.api.gates import health_data_gate
from app.api.profile_models import InjuryArea
from app.db.session import user_transaction
from app.domain.screening import TRAINING_ORDER
from app.errors import ApiError

router = APIRouter()

RED_FLAG_TYPES = frozenset(
    {"nyeri_dada", "pingsan", "sesak_berat", "jantung_berdebar"}
)
SymptomType = Literal[
    "nyeri_dada", "pingsan", "sesak_berat", "jantung_berdebar", "nyeri_sendi"
]
EMERGENCY_NUMBERS = ["112", "119"]  # SAFE-011
JOINT_PAIN_STOP_THRESHOLD = 4  # SAFE-012


class SymptomIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    client_id: uuid.UUID | None = None
    type: SymptomType
    area: InjuryArea | None = None
    score: int | None = Field(default=None, ge=0, le=10)

    @model_validator(mode="after")
    def _validate_joint_pain_fields(self) -> SymptomIn:
        if self.type == "nyeri_sendi":
            if self.area is None:
                raise ValueError("area sendi wajib diisi untuk nyeri_sendi")
            if self.score is None:
                raise ValueError("skor nyeri 0-10 wajib diisi untuk nyeri_sendi")
        return self


def _existing_symptom_response(row, payload: SymptomIn) -> dict[str, object]:
    stored_type, stored_area, stored_score = row[0], row[1], row[2]
    if (stored_type, stored_area, stored_score) != (
        payload.type,
        payload.area,
        payload.score,
    ):
        raise ApiError(
            409,
            "IDEMPOTENCY_KEY_REUSED",
            "client_id sudah dipakai untuk laporan gejala yang berbeda.",
            "client_id",
        )
    stop_session = bool(row[3])
    stop_exercise = bool(row[4])
    recorded = bool(row[5])
    training_status = row[6]
    marked_area = row[7]
    referral = row[8]
    if stop_session:
        message = (
            "Hentikan sesi segera. Hubungi layanan darurat 112 atau 119 "
            "bila gejala berlanjut atau berat. Aplikasi ini bukan pengganti "
            "tenaga kesehatan."
        )
        numbers = list(EMERGENCY_NUMBERS)
    elif stop_exercise:
        message = (
            f"Hentikan gerakan ini dan area {payload.area} ditandai nyeri aktif. "
            "Pertimbangkan konsultasi ke tenaga kesehatan."
        )
        numbers = []
    else:
        message = (
            "Nyeri ringan tidak menghentikan gerakan. "
            "Pantau rasa tidak nyaman saat bergerak."
        )
        numbers = []
    return {
        "type": stored_type,
        "stop_session": stop_session,
        "stop_exercise": stop_exercise,
        "recorded": recorded,
        "training_status": training_status,
        "emergency_numbers": numbers,
        "marked_injury_area": marked_area,
        "referral": referral,
        "duplicate": True,
        "message": message,
    }


@router.post("/symptoms", status_code=201)
def report_symptom(
    payload: SymptomIn,
    user_id: CurrentUser,
    request: Request,
    response: Response,
    _health: None = Depends(health_data_gate),  # noqa: B008
) -> dict[str, object]:
    """API-20: SAFE-011 red flags hold training; SAFE-012 pain >= 4 marks active injury."""
    with user_transaction(database_url(request), user_id) as conn:
        if payload.client_id is not None:
            # Lock the user's screening lookup / idempotency check cleanly.
            existing = conn.execute(
                "select type, area, score, stop_session, stop_exercise, recorded, "
                "       training_status, marked_injury_area, referral "
                "from symptom_reports where user_id = %s and client_id = %s",
                (user_id, payload.client_id),
            ).fetchone()
            if existing is not None:
                body = _existing_symptom_response(existing, payload)
                response.status_code = 200
                return body

        latest = conn.execute(
            "select answers, training_status, nutrition_status "
            "from screenings where user_id = %s "
            "order by created_at desc, id desc limit 1",
            (user_id,),
        ).fetchone()
        current_answers = latest[0] if latest else {}
        if isinstance(current_answers, str):
            current_answers = json.loads(current_answers)
        current_training = latest[1] if latest else "ditahan"
        current_nutrition = latest[2] if latest else "tanpa_target"

        if payload.type in RED_FLAG_TYPES:
            # Never downgrade a stricter status (e.g. 'nonaktif' for pregnancy).
            new_training = (
                "ditahan"
                if TRAINING_ORDER["ditahan"] > TRAINING_ORDER.get(current_training, 0)
                else current_training
            )
            if payload.client_id is not None:
                inserted = conn.execute(
                    "insert into symptom_reports ("
                    "id, user_id, client_id, type, area, score, stop_session, "
                    "stop_exercise, recorded, training_status, marked_injury_area, referral"
                    ") values (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) "
                    "on conflict (user_id, client_id) do nothing returning id",
                    (
                        uuid.uuid4(),
                        user_id,
                        payload.client_id,
                        payload.type,
                        payload.area,
                        payload.score,
                        True,
                        True,
                        True,
                        new_training,
                        None,
                        "dokter",
                    ),
                ).fetchone()
                if inserted is None:
                    existing = conn.execute(
                        "select type, area, score, stop_session, stop_exercise, recorded, "
                        "       training_status, marked_injury_area, referral "
                        "from symptom_reports where user_id = %s and client_id = %s",
                        (user_id, payload.client_id),
                    ).fetchone()
                    response.status_code = 200
                    return _existing_symptom_response(existing, payload)

            updated_answers = dict(current_answers)
            updated_answers["last_red_flag"] = payload.type
            conn.execute(
                "insert into screenings (id, user_id, answers, training_status, nutrition_status) "
                "values (%s, %s, %s, %s, %s)",
                (
                    uuid.uuid4(),
                    user_id,
                    json.dumps(updated_answers),
                    new_training,
                    current_nutrition,
                ),
            )
            conn.commit()
            return {
                "type": payload.type,
                "stop_session": True,
                "stop_exercise": True,
                "training_status": new_training,
                "emergency_numbers": list(EMERGENCY_NUMBERS),
                "marked_injury_area": None,
                "referral": "dokter",
                "message": (
                    "Hentikan sesi segera. Hubungi layanan darurat 112 atau 119 "
                    "bila gejala berlanjut atau berat. Aplikasi ini bukan pengganti "
                    "tenaga kesehatan."
                ),
            }

        # SAFE-012: joint pain >= 4 stops the exercise and marks the area active ('nyeri').
        assert payload.area is not None and payload.score is not None
        stop_exercise = payload.score >= JOINT_PAIN_STOP_THRESHOLD
        marked_area: str | None = payload.area if stop_exercise else None
        referral = "fisioterapis" if stop_exercise else None
        if payload.client_id is not None:
            inserted = conn.execute(
                "insert into symptom_reports ("
                "id, user_id, client_id, type, area, score, stop_session, "
                "stop_exercise, recorded, training_status, marked_injury_area, referral"
                ") values (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) "
                "on conflict (user_id, client_id) do nothing returning id",
                (
                    uuid.uuid4(),
                    user_id,
                    payload.client_id,
                    payload.type,
                    payload.area,
                    payload.score,
                    False,
                    stop_exercise,
                    stop_exercise,
                    current_training,
                    marked_area,
                    referral,
                ),
            ).fetchone()
            if inserted is None:
                existing = conn.execute(
                    "select type, area, score, stop_session, stop_exercise, recorded, "
                    "       training_status, marked_injury_area, referral "
                    "from symptom_reports where user_id = %s and client_id = %s",
                    (user_id, payload.client_id),
                ).fetchone()
                response.status_code = 200
                return _existing_symptom_response(existing, payload)

        if stop_exercise:
            conn.execute(
                "insert into injuries (user_id, area, status, updated_at) "
                "values (%s, %s, 'nyeri', now()) "
                "on conflict (user_id, area) do update set "
                "status = 'nyeri', updated_at = now()",
                (user_id, payload.area),
            )
            conn.commit()
        elif payload.client_id is not None:
            conn.commit()

        if not stop_exercise:
            response.status_code = 200

        return {
            "type": payload.type,
            "stop_session": False,
            "stop_exercise": stop_exercise,
            "recorded": stop_exercise,
            "training_status": current_training,
            "emergency_numbers": [],
            "marked_injury_area": marked_area,
            "referral": referral,
            "message": (
                f"Hentikan gerakan ini dan area {payload.area} ditandai nyeri aktif. "
                "Pertimbangkan konsultasi ke tenaga kesehatan."
                if stop_exercise
                else (
                    "Nyeri ringan tidak menghentikan gerakan. "
                    "Pantau rasa tidak nyaman saat bergerak."
                )
            ),
        }
