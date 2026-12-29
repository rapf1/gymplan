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
    deficit_active: bool = True
    # deficit_active is informational only: SAFE-007's effect is already baked
    # into new_kcal, and no caller branches on this flag.


def _average(weighins: list[float]) -> float:
    return sum(weighins) / len(weighins)


def bmi_of(weight_kg: float, height_cm: float) -> float:
    """BMI in kg/m^2. One definition, used by the rule and by its tests."""
    return weight_kg / ((height_cm / 100) ** 2)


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
    tdee_kcal: int | None = None,
) -> Correction:
    """Decide this fortnight's correction, in PRD F1 safety order."""
    weighins1 = week1.get("weighins", [])
    weighins2 = week2.get("weighins", [])

    # SAFE-007 first, and it stops the *deficit*, not merely the correction:
    # zeroing a correction while leaving TDEE - 385 in place would keep making a
    # user under BMI 18,5 lose weight, which is exactly the harm the rule
    # prevents. The new target becomes maintenance energy.
    if height_cm is not None and weighins1 and weighins2:
        average_weight = _average(weighins1 + weighins2)
        bmi = bmi_of(average_weight, height_cm)
        if bmi < BMI_FLOOR:
            # SAFE-007 is unconditional in the PRD: under 18,5 the deficit stops,
            # whatever the goal. For a non-deficit goal there is nothing to stop,
            # so the target is left as it is rather than being reduced.
            if goal == "turun_lemak":
                maintenance = tdee_kcal if tdee_kcal is not None else current_kcal
                return Correction(
                    0,
                    "safe_007",
                    "IMT di bawah 18,5: defisit dihentikan dan target kembali ke pemeliharaan.",
                    maintenance,
                )
            return Correction(
                0,
                "safe_007",
                "IMT di bawah 18,5: target defisit tidak diberikan.",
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
        reason = "safe_005"

    messages = {
        "ok": "Target disesuaikan dari tren berat dua minggu.",
        "safe_005": "Target dijaga di batas aman kalori minimum.",
        "safe_008": "Berat turun terlalu cepat: target dinaikkan 200 kkal.",
        "data_kurang": "Timbang kurang dari 3 kali di salah satu minggu, belum ada koreksi.",
        "kepatuhan_kurang": "Kepatuhan kurang dari 12 dari 14 hari, belum ada koreksi.",
        "rujuk_ahli_gizi": "Koreksi kumulatif sudah mencapai batas, konsultasikan ke ahli gizi.",
    }
    return Correction(delta, reason, messages.get(reason, ""), new_kcal)
