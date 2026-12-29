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
        marked_area: str | None = None
        if stop_exercise:
            conn.execute(
                "insert into injuries (user_id, area, status, updated_at) "
                "values (%s, %s, 'nyeri', now()) "
                "on conflict (user_id, area) do update set "
                "status = 'nyeri', updated_at = now()",
                (user_id, payload.area),
            )
            marked_area = payload.area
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
            "referral": "fisioterapis" if stop_exercise else None,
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
