"""Screening rules, PRD C1 + SAFE-002.

A pure transcription of the PRD table into code: no network, no clock, no I/O.
The table is the source of truth and each row is cited, so a reviewer can check
the code against PRD C1 line by line.
"""

from __future__ import annotations

from dataclasses import dataclass

TRAINING_ORDER = {"aktif": 0, "ditahan": 1, "nonaktif": 2}
NUTRITION_ORDER = {"target": 0, "tanpa_target": 1, "tersembunyi": 2}

ANSWERS = ("ya", "tidak", "tidak_ingin_menjawab")
QUESTIONS = tuple(f"q{i}" for i in range(1, 11))


@dataclass(frozen=True)
class Effect:
    training: str | None = None
    nutrition: str | None = None


# PRD C1, row by row. None means "does not change this status".
EFFECTS: dict[str, Effect] = {
    "q1": Effect(training="ditahan", nutrition="tanpa_target"),
    "q2": Effect(training="ditahan", nutrition="tanpa_target"),
    "q3": Effect(training="ditahan", nutrition="tanpa_target"),
    "q4": Effect(training="ditahan", nutrition=None),
    "q5": Effect(training="nonaktif", nutrition="tersembunyi"),
    "q6": Effect(training="ditahan", nutrition="tanpa_target"),
    "q7": Effect(training="ditahan", nutrition="tersembunyi"),
    "q8": Effect(training="ditahan", nutrition="tanpa_target"),
    "q9": Effect(training="ditahan", nutrition=None),
    "q10": Effect(training="ditahan", nutrition="tanpa_target"),
}

# PRD C3: which referral the user sees for a given trigger.
REFERRAL_BY_QUESTION = {
    "q1": "dokter", "q2": "dokter", "q3": "dokter", "q4": "dokter",
    "q5": "dokter", "q6": "dokter", "q7": "psikolog", "q8": "dokter",
    "q9": "dokter", "q10": "dokter",
}


def is_positive(answer: str) -> bool:
    """PRD C1: 'tidak ingin menjawab' counts as yes."""
    return answer != "tidak"


def evaluate(answers: dict[str, str]) -> tuple[str, str, str | None]:
    """Return (training_status, nutrition_status, referral).

    SAFE-002: when answers disagree, the strictest status wins for each axis
    independently, so a pregnancy hold is never softened by an unrelated no.
    """
    training = "aktif"
    nutrition = "target"
    triggers: list[str] = []

    for q in QUESTIONS:
        if not is_positive(answers.get(q, "tidak")):
            continue
        triggers.append(q)
        effect = EFFECTS[q]
        if effect.training and TRAINING_ORDER[effect.training] > TRAINING_ORDER[training]:
            training = effect.training
        if effect.nutrition and NUTRITION_ORDER[effect.nutrition] > NUTRITION_ORDER[nutrition]:
            nutrition = effect.nutrition

    # The most concerning trigger decides the referral; Q7 is the only
    # non-doctor route, so it wins only when nothing else fired.
    referral = None
    if triggers:
        referral = "psikolog" if triggers == ["q7"] else "dokter"
    return training, nutrition, referral


def is_clearable(training_status: str, answers: dict[str, str]) -> bool:
    """SAFE-003: only a 'ditahan' hold can be opened by a doctor's note.

    Q5 (pregnancy) is 'nonaktif', which is not a hold but a stop, so it is not
    clearable. UT-12 pins this.
    """
    return training_status == "ditahan" and answers.get("q5") != "ya"
