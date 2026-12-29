"""Skrining dan status akses (PRD C1, SAFE-001 sampai SAFE-003)."""

_TRAINING = {"aktif": 0, "ditahan": 1, "nonaktif": 2}
_NUTRITION = {"target": 0, "tanpa_target": 1, "tersembunyi": 2}

# Efek jawaban "ya" (atau "tidak ingin menjawab") per pertanyaan.
_EFFECTS = {
    1: ("ditahan", "tanpa_target"),
    2: ("ditahan", "tanpa_target"),
    3: ("ditahan", "tanpa_target"),
    4: ("ditahan", "target"),
    5: ("nonaktif", "tersembunyi"),
    6: ("ditahan", "tanpa_target"),
    7: ("ditahan", "tersembunyi"),
    8: ("ditahan", "tanpa_target"),
    9: ("ditahan", "target"),
    10: ("ditahan", "tanpa_target"),
}


def gate(age: int, yes: list[int], cleared: bool = False):
    """Balikin "ditolak", atau (status_latihan, status_gizi)."""
    if age < 19 or age > 60:
        return "ditolak"
    training, nutrition = "aktif", "target"
    for q in yes:
        t, n = _EFFECTS[q]
        if _TRAINING[t] > _TRAINING[training]:
            training = t
        if _NUTRITION[n] > _NUTRITION[nutrition]:
            nutrition = n
    if cleared and training == "ditahan":
        training = "aktif"
    return training, nutrition
