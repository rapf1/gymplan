"""Onboarding profile (API-05, PRD B).

The ranges below are transcribed from PRD section B; each constant carries the
range in a comment so a reviewer can diff the code against the table. Pydantic
produces the field name for the I7 envelope, which is exactly what PRD B asks
for ("pesan yang menyebut field dan rentangnya").
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

Sex = Literal["pria", "wanita"]
WorkActivity = Literal["duduk", "berdiri", "fisik"]
Goal = Literal["naik_otot", "turun_lemak", "kekuatan"]
DietPattern = Literal["bebas", "vegetarian", "vegan"]
InjuryArea = Literal[
    "bahu", "siku", "pergelangan tangan", "punggung bawah",
    "pinggul", "lutut", "pergelangan kaki", "leher",
]
InjuryStatus = Literal["nyeri", "riwayat"]
Allergen = Literal[
    "tidak ada", "kacang tanah", "kacang pohon", "susu", "telur", "ikan",
    "udang dan kerang", "kedelai", "gluten", "wijen", "lainnya",
]
Equipment = Literal[
    "barbell", "dumbbell", "mesin", "kabel", "band", "kettlebell",
    "bangku", "pull-up bar", "berat badan",
]

SESSION_MINUTES = (30, 45, 60, 75, 90)  # PRD B


class InjuryIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    area: InjuryArea
    status: InjuryStatus


class ProfileIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    sex_bmr: Sex
    # Optional when nutrition_status == 'tersembunyi' (PRD B);
    # profile.py enforces presence otherwise.
    height_cm: int | None = Field(default=None, ge=130, le=220)  # PRD B: 130-220 cm
    # PRD B says 1 decimal (35,0-250,0). 70.45 must be refused, not rounded,
    # because silently changing a weight would change every derived target.
    weight_kg: float | None = Field(default=None, ge=35.0, le=250.0, allow_inf_nan=False)
    work_activity: WorkActivity
    recently_active: bool
    experience_months: int = Field(ge=0, le=600)  # PRD B: 0-600
    goal: Goal
    training_days: list[int]
    session_minutes: int
    equipment: list[Equipment]
    injuries: list[InjuryIn] = Field(default_factory=list)
    allergies: list[Allergen]
    diet_pattern: DietPattern = "bebas"
    food_budget_idr: int | None = Field(default=None, ge=15000, le=500000)

    @field_validator("weight_kg")
    @classmethod
    def _one_decimal(cls, value: float | None) -> float | None:
        if value is not None and round(value, 1) != value:
            raise ValueError("berat harus satu angka di belakang koma")
        return value

    @field_validator("training_days")
    @classmethod
    def _2_to_6_days(cls, value: list[int]) -> list[int]:
        if not 2 <= len(set(value)) <= 6:
            raise ValueError("hari latihan harus 2-6 hari")
        if any(d not in range(0, 7) for d in value):
            raise ValueError("hari latihan harus 0-6 (Senin-Minggu)")
        return sorted(set(value))

    @field_validator("session_minutes")
    @classmethod
    def _allowed_duration(cls, value: int) -> int:
        if value not in SESSION_MINUTES:
            raise ValueError("durasi harus salah satu dari 30, 45, 60, 75, 90")
        return value


def as_output(profile: dict, injuries: list[dict]) -> dict[str, object]:
    """The API shape for a profile, including its injuries."""
    out = dict(profile)
    out["injuries"] = injuries
    return out
