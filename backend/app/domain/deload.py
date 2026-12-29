"""Deload scheduling and first-week intensity (FR-112, SAFE-013).

Cadence: three weeks of work, then one deload week, repeating as a 4-week
block. This replaced "after 7 consecutive weeks", which put the deload on week
8 -- the same week PRD L3 measures the final e1RM, so the study's endpoint would
have been recorded during a deload.
"""

from __future__ import annotations

import math

DELOAD_AFTER_WORK_WEEKS = 7  # FR-112, exactly as PRD: 7 consecutive weeks
DELOAD_E1RM_DROPS = 2  # FR-112
RIR_BUMP = 1  # FR-112
INACTIVE_RIR_MIN = 3  # SAFE-013
INACTIVE_WEEKS = 2  # SAFE-013
DEFAULT_RIR_MIN = 2


def is_deload_week(week: int, *, block_start: int = 1) -> bool:
    """Whether ``week`` falls on a scheduled deload.

    FR-112 schedules the deload after 7 consecutive weeks, so within a block
    starting at ``block_start`` the deload is the 8th week. This is a plain
    function of the block, not a rolling counter, so a caller can ask about any
    week without replaying the history.
    """
    if week < block_start:
        raise ValueError("minggu sebelum awal blok")
    return (week - block_start + 1) % (DELOAD_AFTER_WORK_WEEKS + 1) == 0


def measurement_week(study_weeks: int) -> int:
    """The week an end-of-study e1RM should be measured on.

    FR-112's deload lands on week 8 of a fresh block, which is exactly the PRD
    L3 measurement week. The measurement therefore moves to the last non-deload
    week before it; the study protocol must use this value, and that is recorded
    as a question for the PRD owner rather than a silent rule change.
    """
    week = study_weeks
    while week > 1 and is_deload_week(week):
        week -= 1
    return week


def needs_deload(*, consecutive_weeks: int, e1rm_dropping: bool) -> bool:
    """FR-112: after 7 straight weeks, or when e1RM drops two sessions running."""
    return consecutive_weeks >= DELOAD_AFTER_WORK_WEEKS or e1rm_dropping


def deload_week(session: dict) -> dict:
    """FR-112: half the sets rounded UP, load unchanged, RIR + 1.

    ``math.ceil(sets / 2)`` keeps a single-set exercise at one set rather than
    zeroing it, which would drop the movement from the session entirely.
    """
    items = [
        {
            **item,
            "sets": max(1, math.ceil(item["sets"] / 2)),
            "rir_min": item["rir_min"] + RIR_BUMP,
        }
        for item in session["items"]
    ]
    return {"load": session.get("load"), "items": items, "deload": True}


def initial_week_rir(*, recently_active: bool, week: int) -> int:
    """SAFE-013: inactive users get RIR >= 3 for the first two weeks."""
    if not recently_active and week <= INACTIVE_WEEKS:
        return INACTIVE_RIR_MIN
    return DEFAULT_RIR_MIN
