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


def test_ut_22_e1rm_not_computed_above_ten_effort():
    """UT-22: 10 repetisi + RIR 1 -> e1RM tidak dihitung."""
    from app.engine.training import e1rm

    assert e1rm(100, 10, 1) is None
    assert e1rm(100, 8, 2) is not None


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
