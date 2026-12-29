"""Kapasitas, progresi, dan penyusunan volume (PRD D dan F). Angka: HEURISTIK/ASUMSI."""

import math

PATTERNS = {  # pola: (otot utama, otot bantu)
    "squat": ("quads", ["glute"]), "hinge": ("hamstring", ["glute"]),
    "lunge": ("quads", ["glute"]), "knee_flex": ("hamstring", []),
    "hip_thrust": ("glute", []), "h_push": ("dada", ["bahu", "triceps"]),
    "v_push": ("bahu", ["triceps"]), "h_pull": ("punggung", ["biceps"]),
    "v_pull": ("punggung", ["biceps"]), "fly": ("dada", []), "lateral": ("bahu", []),
    "rear": ("bahu", ["punggung"]), "curl": ("biceps", []), "ext": ("triceps", []),
    "calf": ("betis", []), "core": ("core", []),
}
TEMPLATES = {
    "full_a": ["squat", "h_push", "h_pull", "hinge", "core"],
    "full_b": ["hinge", "h_push", "v_pull", "lunge", "v_push", "curl", "ext"],
    "full_c": ["lunge", "h_push", "v_pull", "hip_thrust", "calf", "core"],
    "upper_a": ["h_push", "h_pull", "v_push", "v_pull", "curl", "ext"],
    "upper_b": ["v_push", "v_pull", "h_push", "h_pull", "ext", "curl"],
    "lower_a": ["squat", "hinge", "lunge", "knee_flex", "calf", "core"],
    "lower_b": ["hinge", "squat", "knee_flex", "lunge", "calf", "core"],
    "push": ["h_push", "v_push", "fly", "lateral", "ext"],
    "pull": ["v_pull", "h_pull", "rear", "curl"],
    "legs": ["squat", "hinge", "lunge", "knee_flex", "calf"],
}
SPLITS = {
    2: ["full_a", "full_b"],
    3: ["full_a", "full_b", "full_c"],
    4: ["upper_a", "lower_a", "upper_b", "lower_b"],
    5: ["upper_a", "lower_a", "push", "pull", "legs"],
    6: ["push", "pull", "legs", "push", "pull", "legs"],
}
MAJOR = ["dada", "punggung", "bahu", "quads", "hamstring", "glute"]


def capacity(minutes: int, rest_seconds: int) -> int:  # FR-102
    return int((minutes - 8) * 60 // (45 + rest_seconds))


def weekly_volume(sessions):
    volume = {}
    for _, exercises in sessions:
        for pattern, sets in exercises:
            main, helpers = PATTERNS[pattern]
            volume[main] = volume.get(main, 0) + sets
            for muscle in helpers:
                volume[muscle] = volume.get(muscle, 0) + 0.5 * sets
    return volume


def plan(days, minutes, rest, base_sets, max_sets, weekly_target):
    cap = capacity(minutes, rest)
    min_sets = min(base_sets, max(1, cap // 4))
    sessions = []
    for name in SPLITS[days]:
        exercises = []
        for pattern in TEMPLATES[name]:
            if sum(s for _, s in exercises) + min_sets <= cap:
                exercises.append([pattern, min_sets])
        sessions.append((name, exercises))

    changed = True
    while changed:
        changed = False
        for _, exercises in sessions:
            for item in exercises:
                muscle = PATTERNS[item[0]][0]
                if (muscle in MAJOR and item[1] < max_sets
                        and sum(s for _, s in exercises) < cap
                        and weekly_volume(sessions).get(muscle, 0) < weekly_target):
                    item[1] += 1
                    changed = True

    volume = weekly_volume(sessions)
    return {
        "capacity": cap,
        "min_sets": min_sets,
        "sessions": sessions,
        "volume": {m: volume.get(m, 0) for m in MAJOR},
        "frequency": {
            m: sum(any(m in (PATTERNS[p][0], *PATTERNS[p][1]) for p, _ in ex)
                   for _, ex in sessions)
            for m in MAJOR
        },
        "warnings": [m for m in MAJOR if volume.get(m, 0) < 4],
    }


def floor_step(load: float, step: float) -> float:
    return math.floor(load / step + 1e-9) * step


def progress(load, step, reps, rirs, high, rir_min, current_high):
    """Progresi ganda (FR-107, FR-108). Balikin (beban, batas_atas_repetisi)."""
    if all(r >= current_high for r in reps) and all(x >= rir_min for x in rirs):
        if load == 0:
            # FR-108: bodyweight progresses reps up to high + 5 (no divide by zero).
            return load, min(high + 5, current_high + 5)
        if step / load <= 0.10 or current_high >= high + 5:
            return load + step, high
        return load, high + 5
    return load, current_high


def load_after_gap(load, step, gap_days):  # FR-115
    if gap_days < 14:
        return load
    return floor_step(load * (0.9 if gap_days < 28 else 0.8), step)


E1RM_MAX_EFFORT = 10  # FR-111, exactly as PRD line 299: reps + RIR <= 10
# The PRD caps the formula at reps + RIR <= 10 and labels the formula BELUM
# TERVERIFIKASI. Raising the cap would have made beginner prescriptions usable,
# but PRD numbers win over code (CLAUDE.md), so the cap stays at 10 and the
# consequence is recorded as a known gap in progress.txt: with 8-12 reps at RIR
# 2-3 almost no beginner set yields an e1RM, so the FR-112 e1RM-drop trigger and
# the L3 research measurement have little data until the PRD is amended.


def e1rm(load, reps, rir):  # FR-111, rumus belum terverifikasi
    """Estimated 1RM. Refuses effort beyond the PRD cap rather than extrapolating."""
    if reps + rir > E1RM_MAX_EFFORT:
        return None
    return load * (1 + (reps + rir) / 30)
