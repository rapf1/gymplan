"""Load progression across weeks (SAFE-009, SAFE-010, FR-107).

The engine's ``progress`` decides whether a single session earns a load bump.
This module adds the *weekly* constraints the engine leaves to the caller:
SAFE-009 (at most one load increase per exercise per week) and SAFE-010 (volume
rises at most 2 sets per muscle per week).
"""

from __future__ import annotations

from app.engine.training import progress

MAX_LOAD_INCREASES_PER_WEEK = 1  # SAFE-009
MAX_WEEKLY_SET_INCREASE = 2  # SAFE-010


def increases_by_week(history: list[dict]) -> dict[int, int]:
    """Count how many times the load actually rose, per week.

    Derived from the recorded loads, not from re-running the rule: the history
    is what happened, so the count cannot drift from reality.
    """
    counts: dict[int, int] = {}
    for previous, session in zip(history, history[1:], strict=False):
        if float(session["load"]) > float(previous["load"]):
            counts[session["week"]] = counts.get(session["week"], 0) + 1
    return counts


def next_load(history: list[dict], *, step: float, high: int, rir_min: int) -> float:
    """The load to prescribe next, honouring SAFE-009.

    ``history`` is the exercise's sessions in chronological order, each with
    ``load``, ``reps``, ``rir`` and ``week``. The engine is asked what the last
    session would earn; a bump is suppressed when that week already had one.
    """
    if not history:
        return 0.0

    last = history[-1]
    current = float(last["load"])
    proposed, _high = progress(
        current, step, last["reps"], last["rir"], high, rir_min, high
    )
    if proposed <= current:
        return current

    # SAFE-009: one increase already banked this week -> hold.
    if increases_by_week(history).get(last["week"], 0) >= MAX_LOAD_INCREASES_PER_WEEK:
        return current
    return proposed


def allowed_weekly_sets(*, previous_week_sets: int, target: int) -> int:
    """SAFE-010: never jump more than 2 sets per muscle in one week."""
    return max(previous_week_sets, min(target, previous_week_sets + MAX_WEEKLY_SET_INCREASE))
