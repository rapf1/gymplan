"""Adherence (FR-116).

A session counts as completed at least half its sets were logged. The
denominator is the sessions *planned for that calendar week*; rescheduling a
session into a later week must not shrink it, otherwise a bad week would look
better for having been moved.
"""

from __future__ import annotations

COMPLETION_FRACTION = 0.5


def session_completed(*, sets_logged: int, sets_planned: int) -> bool:
    """FR-116: at least 50% of the planned sets recorded."""
    if sets_planned <= 0:
        return False
    return sets_logged / sets_planned >= COMPLETION_FRACTION


def adherence(*, completed: int, planned: int) -> float:
    """FR-116: completed sessions / planned sessions, 0 when nothing was planned."""
    if planned <= 0:
        return 0.0
    return completed / planned


def adherence_after_reschedule(*, completed: int, planned: int, rescheduled: int) -> float:
    """FR-116: moving a session never lowers the week's denominator.

    ``rescheduled`` is accepted so callers must state it; the value does not
    change the result, and that is the point -- the rule is that a reschedule
    is ignored here, not that it is subtracted somewhere else.
    """
    del rescheduled  # deliberately unused: the denominator must not shrink
    return adherence(completed=completed, planned=planned)
