"""Two-weekly energy correction (FR-207, SAFE-007, SAFE-008, SAFE-005).

Wraps the engine's ``correction`` with the safety ordering that PRD F1 demands:
safety rules outrank the target, so SAFE-007 (stop the deficit when BMI is low)
and SAFE-008 (raise 200 kcal when weight falls fast) are applied to the result,
not negotiated with it.
"""

from __future__ import annotations

from dataclasses import dataclass

from app.domain.age import age_on  # noqa: F401  (re-exported for callers)
from app.engine.nutrition import FLOOR_KCAL
from app.engine.nutrition import correction as engine_correction

BMI_FLOOR = 18.5  # SAFE-007
FAST_LOSS_PCT = 1.0  # SAFE-008


@dataclass(frozen=True)
class Correction:
    correction_kcal: int
    reason: str
    message: str
    new_kcal: int


def _average(weighins: list[float]) -> float:
    return sum(weighins) / len(weighins)


def rate_per_week(week1: list[float], week2: list[float]) -> float:
    """Percentage weight change per week, positive = gaining.

    FR-207 defines it as (mean week 2 - mean week 1) / mean week 1, over a
    two-week window, so a flat value means no change at all.
    """
    first, second = _average(week1), _average(week2)
    return (second - first) / first * 100


def evaluate_correction(
    *,
    goal: str,
    week1: dict,
    week2: dict,
    days_followed: int,
    cumulative: int,
    sex: str,
    current_kcal: int,
    height_cm: float | None = None,
) -> Correction:
    """Decide this fortnight's correction, in PRD F1 safety order."""
    weighins1 = week1.get("weighins", [])
    weighins2 = week2.get("weighins", [])

    # SAFE-007 first: never push a deficit on someone already underweight.
    if height_cm is not None and weighins1 and weighins2:
        average_weight = _average(weighins1 + weighins2)
        bmi = average_weight / ((height_cm / 100) ** 2)
        if bmi < BMI_FLOOR:
            return Correction(
                0,
                "safe_007",
                "IMT di bawah 18,5: defisit dihentikan dan target ditahan.",
                current_kcal,
            )

    rate = rate_per_week(weighins1, weighins2) if weighins1 and weighins2 else 0.0
    delta, reason = engine_correction(
        goal, rate, cumulative, len(weighins1), len(weighins2), days_followed
    )

    # SAFE-005 outranks a downward correction: no target below the floor.
    new_kcal = current_kcal + delta
    if new_kcal < FLOOR_KCAL[sex]:
        delta = FLOOR_KCAL[sex] - current_kcal
        new_kcal = FLOOR_KCAL[sex]

    messages = {
        "ok": "Target disesuaikan dari tren berat dua minggu.",
        "safe_008": "Berat turun terlalu cepat: target dinaikkan 200 kkal.",
        "data_kurang": "Timbang kurang dari 3 kali di salah satu minggu, belum ada koreksi.",
        "kepatuhan_kurang": "Kepatuhan kurang dari 12 dari 14 hari, belum ada koreksi.",
        "rujuk_ahli_gizi": "Koreksi kumulatif sudah mencapai batas, konsultasikan ke ahli gizi.",
    }
    return Correction(delta, reason, messages.get(reason, ""), new_kcal)
