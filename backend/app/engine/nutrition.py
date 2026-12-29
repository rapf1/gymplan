"""Energi, makro, dan koreksi (PRD E dan F). Pemanggil wajib cek gate() dulu."""

import math

FLOOR_KCAL = {"pria": 1500, "wanita": 1200}  # SAFE-005, PEDOMAN
MAX_DEFICIT = 500  # SAFE-006, PAPER
MAX_CUMULATIVE_CORRECTION = 300  # HEURISTIK


def round_half_up(x: float, step: int = 1) -> int:
    return math.floor(x / step + 0.5 + 1e-9) * step


def bmr(sex: str, weight: float, height: float, age: int) -> float:
    return 10 * weight + 6.25 * height - 5 * age + (5 if sex == "pria" else -161)


def pal(work: str, days: int) -> float:  # ASUMSI dalam rentang FAO
    if work == "duduk":
        return 1.40 if days <= 2 else 1.55
    return 1.55 if days <= 2 else 1.75


def target(sex, age, height, weight, work, days, goal, correction_kcal=0):
    """weight = rata-rata 7 hari (atau berat onboarding kalau belum ada timbang)."""
    base = bmr(sex, weight, height, age) * pal(work, days)
    tdee = base + correction_kcal
    height_m2 = (height / 100) ** 2
    bmi = weight / height_m2
    notes, deficit = [], 0.0

    if goal == "turun_lemak" and bmi >= 18.5:
        deficit = min(MAX_DEFICIT, 0.005 * weight * 7700 / 7)
        energy = base - deficit + correction_kcal
    elif goal == "turun_lemak":
        energy = tdee
        notes.append("IMT<18.5: tanpa defisit")
    elif goal == "naik_otot" and bmi < 27.5:
        energy = base * 1.10 + correction_kcal
    else:
        energy = tdee

    kcal = round_half_up(energy, 10)
    if deficit and tdee - kcal > MAX_DEFICIT:  # pengaman pembulatan
        kcal += 10
    if kcal < FLOOR_KCAL[sex]:
        kcal = FLOOR_KCAL[sex]
        notes.append("batas bawah energi")

    protein = round_half_up(1.6 * min(weight, 27.5 * height_m2))
    fat = round_half_up(kcal * 0.25 / 9)
    carbs = round_half_up((kcal - 4 * protein - 9 * fat) / 4)
    return {
        "kcal": kcal, "protein_g": protein, "fat_g": fat, "carb_g": carbs,
        "tdee": tdee, "deficit": deficit, "bmi": bmi, "notes": notes,
    }


def correction(goal, rate, cumulative, weighins_w1, weighins_w2, days_followed):
    """rate = % berat per minggu, positif berarti naik. Balikin (kkal, alasan)."""
    if weighins_w1 < 3 or weighins_w2 < 3:
        return 0, "data_kurang"
    loss = -rate
    if goal == "turun_lemak" and loss > 1.0:
        return 200, "safe_008"  # tanpa syarat kepatuhan dan batas kumulatif
    if days_followed < 12:
        return 0, "kepatuhan_kurang"
    if goal == "turun_lemak":
        delta = -100 if loss < 0.25 else 0 if loss <= 0.75 else 100
    elif goal == "naik_otot":
        delta = 100 if rate < 0.10 else 0 if rate <= 0.50 else -100
    else:
        delta = -100 if rate > 0.25 else 100 if rate < -0.25 else 0
    if abs(cumulative + delta) > MAX_CUMULATIVE_CORRECTION:
        return 0, "rujuk_ahli_gizi"
    return delta, "ok"
