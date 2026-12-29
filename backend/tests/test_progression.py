"""T-022: progression, calibration, load rounding (FR-106..FR-111, SAFE-009/010).

UT-17..UT-19 and UT-22 pin the engine; SAFE-009 is the extra rule this task
adds: at most one load increase per exercise per week, enforced even when the
double-progression rule would fire twice.
"""

from __future__ import annotations

import datetime as dt
import time
import uuid

import jwt
import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app

SECRET = b"progression-test-secret-012345678"
KID = "test"
NOW = int(time.time())
PINNED_TODAY = dt.date(2026, 12, 29)
QUESTIONS = [f"q{i}" for i in range(1, 11)]


@pytest.fixture(autouse=True)
def _pin_clock(monkeypatch):
    from app.api import age as age_module
    from app.domain import rescreening

    monkeypatch.setattr(age_module, "today_utc", lambda: PINNED_TODAY)
    monkeypatch.setattr(rescreening, "today_utc", lambda: PINNED_TODAY)


def _client(dsn):
    return TestClient(
        create_app(settings=Settings(auth_keys={KID: SECRET}, auth_algorithms=["HS256"],
                                     database_url=dsn)),
        raise_server_exceptions=False,
    )


def _token(user_id: uuid.UUID) -> str:
    return jwt.encode({"sub": str(user_id), "iat": NOW, "exp": NOW + 3600}, SECRET,
                      algorithm="HS256", headers={"kid": KID})


# ------------------------------------------------------------------ UT-17..19


def test_ut_17_small_step_increases_load():
    """UT-17: 20 kg, lompatan 2, semua 12 repetisi -> 22 kg."""
    from app.engine.training import progress

    load, high = progress(20, 2, [12, 12, 12], [2, 2, 2], high=12, rir_min=2,
                          current_high=12)
    assert load == 22
    assert high == 12


def test_ut_18_large_step_raises_reps_first():
    """UT-18: 10 kg, lompatan 2 (>10%), semua 12 -> beban tetap, batas atas 17."""
    from app.engine.training import progress

    load, high = progress(10, 2, [12, 12, 12], [2, 2, 2], high=12, rir_min=2,
                          current_high=12)
    assert load == 10
    assert high == 17


def test_ut_19_after_reps_ceiling_load_goes_up():
    """UT-19: 10 kg, lompatan 2, semua 17 repetisi -> 12 kg, batas atas kembali 12."""
    from app.engine.training import progress

    load, high = progress(10, 2, [17, 17, 17], [2, 2, 2], high=12, rir_min=2,
                          current_high=17)
    assert load == 12
    assert high == 12


def test_ut_22_e1rm_not_computed_above_effort_cap():
    """UT-22: 10 reps at RIR 1 (11 total effort) is beyond the cap -> None.

    The cap is 10, exactly as FR-111 states. An earlier attempt raised it to 15
    so beginner prescriptions would produce an e1RM, but the PRD pins the number
    and CLAUDE.md makes PRD numbers win over code, so it is back to 10. The
    resulting gap (almost no beginner set yields an e1RM) is pinned separately by
    test_prd_gap_e1rm_is_unreachable_for_beginner_prescriptions and recorded in
    progress.txt for a PRD amendment.
    """
    from app.engine.training import e1rm

    assert e1rm(100, 10, 1) is None       # 11 effort -> above the PRD cap of 10
    assert e1rm(100, 12, 3) is None       # 15 effort
    assert e1rm(100, 8, 2) is not None    # exactly 10 effort is the boundary
    assert e1rm(100, 7, 3) is not None    # 10 effort


def test_prd_gap_e1rm_is_unreachable_for_beginner_prescriptions():
    """Documents a real contradiction in the PRD, pinned so it cannot drift.

    FR-111 caps the formula at reps + RIR <= 10. PRD D2 prescribes 8-12 reps at
    RIR 2-3 for a beginner, i.e. effort 10-15. Only the very first cell (8 reps,
    RIR 2) is inside the cap, so 1 of 10 compound cells and 0 of 12 isolation
    cells produce an e1RM. That starves the FR-112 e1RM-drop trigger and the L3
    research measurement.

    This test asserts the *current* (PRD-faithful) behaviour rather than the
    behaviour we would prefer: PRD numbers win over code (CLAUDE.md). Changing
    either the cap or the rep ranges is a PRD decision, recorded in progress.txt.
    """
    from app.engine.training import E1RM_MAX_EFFORT, e1rm

    assert E1RM_MAX_EFFORT == 10, "batas FR-111 harus sama dengan PRD"

    compound_cells = [(r, rir) for r in range(8, 13) for rir in (2, 3)]
    reachable = [(r, rir) for r, rir in compound_cells if e1rm(20.0, r, rir) is not None]
    assert reachable == [(8, 2)], f"sel majemuk yang menghasilkan e1RM: {reachable}"

    isolation_cells = [(r, rir) for r in range(10, 16) for rir in (2, 3)]
    assert all(e1rm(10.0, r, rir) is None for r, rir in isolation_cells), (
        "tidak ada sel isolasi pemula yang menghasilkan e1RM"
    )


# ------------------------------------------------------------------ FR-110


@pytest.mark.parametrize("load, step, expected", [
    (103.0, 2.5, 102.5),   # rounds DOWN to the 2.5 grid
    (103.0, 2.0, 102.0),   # rounds DOWN to the 2.0 grid
    (103.0, 5.0, 100.0),   # rounds DOWN to the 5.0 grid
    (103.0, 4.0, 100.0),   # rounds DOWN to the 4.0 grid
    (100.0, 2.5, 100.0),   # already on the grid -> unchanged
])
def test_fr_110_load_rounds_down_to_step(load, step, expected):
    """FR-110: barbell 2,5 / dumbbell 2 / machine 5 / kettlebell 4, rounded down.

    103,0 with a 2,5 grid gives 102,5; with a 5,0 grid it gives 100,0. Never up.
    """
    from app.engine.training import floor_step

    assert floor_step(load, step) == expected
    assert floor_step(load, step) <= load


# ------------------------------------------------------------------ SAFE-009


def test_safe_009_only_one_increase_per_exercise_per_week():
    """SAFE-009: a second increase in the same week must be refused.

    Week 1 already recorded one rise (20 -> 22). A further qualifying session
    in that same week must not push to 24.
    """
    from app.domain.progression import increases_by_week, next_load

    week = [
        {"load": 20.0, "reps": [12, 12, 12], "rir": [2, 2, 2], "week": 1},
        {"load": 22.0, "reps": [12, 12, 12], "rir": [2, 2, 2], "week": 1},
    ]
    assert increases_by_week(week) == {1: 1}
    assert next_load(week, step=2.0, high=12, rir_min=2) == 22.0


def test_safe_009_allows_a_new_increase_next_week():
    from app.domain.progression import next_load

    history = [
        {"load": 20.0, "reps": [12, 12, 12], "rir": [2, 2, 2], "week": 1},
        {"load": 22.0, "reps": [12, 12, 12], "rir": [2, 2, 2], "week": 1},
        {"load": 22.0, "reps": [12, 12, 12], "rir": [2, 2, 2], "week": 2},
    ]
    assert next_load(history, step=2.0, high=12, rir_min=2) == 24.0


# ------------------------------------------------------------------ SAFE-010


def test_safe_010_volume_rises_at_most_two_sets_per_muscle_per_week():
    from app.domain.progression import allowed_weekly_sets

    assert allowed_weekly_sets(previous_week_sets=6, target=10) == 8
    assert allowed_weekly_sets(previous_week_sets=6, target=7) == 7
    # Never below what is already prescribed.
    assert allowed_weekly_sets(previous_week_sets=6, target=5) == 6
