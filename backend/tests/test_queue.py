"""T-023: deload, queue, gap reset, adherence (FR-112, FR-114..FR-116, SAFE-013)."""

from __future__ import annotations

import pytest

# ------------------------------------------------------------------ UT-20


@pytest.mark.parametrize("gap, expected", [(13, 40.0), (14, 35.0), (27, 35.0), (28, 30.0)])
def test_ut_20_load_after_gap(gap, expected):
    """UT-20: 40 kg with gaps 13/14/28 days -> 40, 35, 30 kg.

    14-27 days keeps 90%; 28+ drops to 80%. The 13-day case is unchanged.
    """
    from app.engine.training import load_after_gap

    assert load_after_gap(40, 5, gap) == expected


# ------------------------------------------------------------------ FR-112


def test_fr_112_deload_halves_sets_and_adds_one_rir():
    """FR-112: deload week = half the sets rounded UP, same load, RIR + 1."""
    from app.domain.deload import deload_week

    session = {"load": 60.0, "items": [
        {"exercise_id": "squat", "sets": 3, "rir_min": 2},
        {"exercise_id": "bench", "sets": 4, "rir_min": 1},
    ]}
    out = deload_week(session)

    assert [i["sets"] for i in out["items"]] == [2, 2]  # 3/2->2, 4/2->2
    assert [i["rir_min"] for i in out["items"]] == [3, 2]
    assert out["deload"] is True


def test_fr_112_deload_never_goes_below_one_set():
    from app.domain.deload import deload_week

    out = deload_week({"load": 20.0, "items": [{"exercise_id": "curl", "sets": 1, "rir_min": 2}]})
    assert out["items"][0]["sets"] == 1


def test_fr_112_deload_after_seven_weeks_falls_on_week_eight():
    """FR-112 as written: after 7 consecutive weeks the 8th is a deload.

    This is a genuine PRD problem, not a coding preference: PRD L3 measures the
    final e1RM on week 8, so the study endpoint lands on a deload week. The rule
    is kept as the PRD states it, and the collision is handled on the study side
    via ``measurement_week``; the underlying contradiction is recorded in
    progress.txt as a question for the PRD owner.
    """
    from app.domain.deload import is_deload_week, needs_deload

    assert needs_deload(consecutive_weeks=7, e1rm_dropping=False) is True
    assert needs_deload(consecutive_weeks=6, e1rm_dropping=False) is False
    assert [is_deload_week(w) for w in range(1, 10)] == [
        False, False, False, False, False, False, False, True, False,
    ]


def test_fr_112_measurement_week_avoids_a_deload():
    """The L3 endpoint moves off the deload week rather than changing FR-112."""
    from app.domain.deload import is_deload_week, measurement_week

    assert is_deload_week(8) is True
    assert measurement_week(study_weeks=8) == 7
    assert is_deload_week(measurement_week(study_weeks=8)) is False


def test_fr_112_needs_deload_after_seven_weeks():
    """FR-112 as written: seven consecutive weeks, or a falling e1RM."""
    from app.domain.deload import needs_deload

    assert needs_deload(consecutive_weeks=7, e1rm_dropping=False) is True
    assert needs_deload(consecutive_weeks=6, e1rm_dropping=False) is False
    assert needs_deload(consecutive_weeks=2, e1rm_dropping=True) is True


# ------------------------------------------------------------------ FR-114


def test_fr_114_missed_session_goes_to_the_front_of_the_queue():
    """FR-114: sessions form a queue, so a missed session surfaces next time."""
    from app.domain.queue import next_session

    queue = ["full_a", "full_b", "full_c"]
    # Two sessions done out of order: B was missed when A completed.
    upcoming = next_session(queue, completed=["full_a"])
    assert upcoming == "full_b"
    upcoming = next_session(queue, completed=["full_a", "full_c"])
    assert upcoming == "full_b", "sesi terlewat harus muncul lebih dulu"


def test_fr_114_queue_restarts_after_a_full_cycle():
    from app.domain.queue import next_session

    assert next_session(["full_a", "full_b"], completed=["full_a", "full_b"]) == "full_a"


# ------------------------------------------------------------------ FR-116


def test_fr_116_adherence_uses_completed_over_planned():
    """FR-116: completed = at least 50% of sets logged; rescheduling keeps the denominator."""
    from app.domain.adherence import adherence, session_completed

    assert session_completed(sets_logged=5, sets_planned=10) is True
    assert session_completed(sets_logged=4, sets_planned=10) is False
    assert adherence(completed=3, planned=4) == pytest.approx(0.75)
    assert adherence(completed=0, planned=0) == 0.0


def test_fr_116_reschedule_does_not_shrink_the_denominator():
    from app.domain.adherence import adherence_after_reschedule

    # Two sessions originally planned, one rescheduled into the next week:
    # the week they were planned for still counts both.
    assert adherence_after_reschedule(completed=1, planned=2, rescheduled=1) == pytest.approx(0.5)


# ------------------------------------------------------------------ SAFE-013


def test_safe_013_inactive_users_start_with_lower_volume_and_higher_rir():
    """SAFE-013: not active in the last 3 months -> start volume, RIR >= 3, 2 weeks."""
    from app.domain.deload import initial_week_rir

    assert initial_week_rir(recently_active=False, week=1) == 3
    assert initial_week_rir(recently_active=False, week=2) == 3
    assert initial_week_rir(recently_active=False, week=3) == 2
    assert initial_week_rir(recently_active=True, week=1) == 2
