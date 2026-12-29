"""Deload scheduling and first-week intensity (FR-112, SAFE-013)."""

from __future__ import annotations

import math

DELOAD_AFTER_WEEKS = 7  # FR-112
DELOAD_E1RM_DROPS = 2  # FR-112
RIR_BUMP = 1  # FR-112
INACTIVE_RIR_MIN = 3  # SAFE-013
INACTIVE_WEEKS = 2  # SAFE-013
DEFAULT_RIR_MIN = 2


def needs_deload(*, consecutive_weeks: int, e1rm_dropping: bool) -> bool:
    """FR-112: after 7 straight weeks, or when e1RM drops two sessions running."""
    return consecutive_weeks >= DELOAD_AFTER_WEEKS or e1rm_dropping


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
