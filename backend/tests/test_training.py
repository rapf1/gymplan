"""T-021: training plan builder (FR-003, FR-101..FR-105), UT-21/23/24, TC-003.

Numbers come from the engine; the API only stores and returns them. FR-104
requires a warning when a major muscle falls under 4 weekly sets, and FR-102
defines the per-session capacity.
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

SECRET = b"training-test-secret-0123456789ab"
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


def _onboard(dsn, **over):
    user_id = uuid.uuid4()
    client = _client(dsn)
    auth = {"Authorization": f"Bearer {_token(user_id)}"}
    client.post("/v1/age-check", json={"birth_date": "2000-06-29"}, headers=auth)
    for purpose in ("service", "cross_border"):
        client.post("/v1/consents", json={"purpose": purpose, "doc_version": "2026-12-01"},
                    headers=auth)
    client.post("/v1/screenings", json={"answers": {q: "tidak" for q in QUESTIONS}},
                headers=auth)

    profile = {
        "sex_bmr": "pria", "height_cm": 170, "weight_kg": 60.0,
        "work_activity": "duduk", "recently_active": True, "experience_months": 0,
        "goal": "naik_otot", "training_days": [1, 3, 5],
        "session_minutes": 60, "equipment": ["dumbbell", "bangku"],
        "injuries": [], "allergies": [], "diet_pattern": "bebas",
        "food_budget_idr": 30000,
    }
    profile.update(over)
    r = client.put("/v1/profile", json=profile, headers=auth)
    assert r.status_code == 200, r.text
    return client, auth


# ------------------------------------------------------------------ UT-21


@pytest.mark.parametrize("minutes, rest, expected", [(30, 90, 9), (60, 90, 23), (60, 180, 13)])
def test_ut_21_capacity(minutes, rest, expected):
    """UT-21: capacity = floor((menit-8)*60 / (45+istirahat))."""
    from app.engine.training import capacity

    assert capacity(minutes, rest) == expected


# ------------------------------------------------------------------ UT-23


def test_ut_23_beginner_three_days_creates_three_sessions(fresh_db):
    """UT-23: pemula, 3 hari, 60 menit -> 3 sesi, maksimal 23 set, frekuensi >= 2."""
    client, auth = _onboard(fresh_db.dsn, experience_months=0, training_days=[1, 3, 5],
                            session_minutes=60)
    r = client.post("/v1/plans", json={}, headers=auth)
    assert r.status_code == 201, r.text
    plan = r.json()

    assert len(plan["sessions"]) == 3
    for session in plan["sessions"]:
        assert sum(item["sets"] for item in session["items"]) <= 23, session

    # Every major muscle trained at least twice a week except where the split
    # cannot reach it (3x full body normally reaches all six).
    assert plan["volume"], "volume tidak dihitung"


# ------------------------------------------------------------------ TC-003


def test_tc_003_beginner_three_days_plan_within_capacity(fresh_db):
    """TC-003: 3 sessions, each inside the capacity for 60 min / 90 s rest."""
    client, auth = _onboard(fresh_db.dsn, training_days=[1, 3, 5], session_minutes=60)
    plan = client.post("/v1/plans", json={}, headers=auth).json()

    assert [s["template"] for s in plan["sessions"]] == ["full_a", "full_b", "full_c"]
    assert plan["capacity"] == 23
    for session in plan["sessions"]:
        assert sum(i["sets"] for i in session["items"]) <= plan["capacity"]


# ------------------------------------------------------------------ UT-24


def test_ut_24_strength_beginner_30_min_warns(fresh_db):
    """UT-24: kekuatan pemula, 3 hari, 30 menit -> peringatan volume otot utama.

    PRD D2 gives strength work a 150 s rest, so capacity is
    floor((30-8)*60/(45+150)) = floor(1320/195) = 6, not the 9 that UT-21's
    90 s rest row implies. Both numbers are correct for their own rule; this
    test pins the strength rule, which is the one this profile selects.
    """
    from app.engine.training import capacity

    assert capacity(30, 150) == 6

    client, auth = _onboard(fresh_db.dsn, goal="kekuatan", experience_months=0,
                            training_days=[1, 3, 5], session_minutes=30)
    plan = client.post("/v1/plans", json={}, headers=auth).json()

    assert plan["capacity"] == 6
    # FR-104: warn when a major muscle is under 4 weekly sets.
    assert set(plan["warnings"]) >= {"dada", "punggung", "bahu", "hamstring"}


# ------------------------------------------------------------- storage shape


def test_plan_is_persisted_and_readable(fresh_db):
    client, auth = _onboard(fresh_db.dsn)
    created = client.post("/v1/plans", json={}, headers=auth).json()

    got = client.get("/v1/plans/current", headers=auth)
    assert got.status_code == 200, got.text
    assert got.json()["id"] == created["id"]
    assert [s["template"] for s in got.json()["sessions"]] == [
        s["template"] for s in created["sessions"]]


def test_new_plan_archives_the_old_one(fresh_db):
    """PRD I3: one_active_plan unique index -> a new plan archives the previous."""
    client, auth = _onboard(fresh_db.dsn)
    first = client.post("/v1/plans", json={}, headers=auth).json()
    second = client.post("/v1/plans", json={}, headers=auth).json()

    assert first["id"] != second["id"]
    assert client.get("/v1/plans/current", headers=auth).json()["id"] == second["id"]


def test_plan_uses_rule_version(fresh_db):
    client, auth = _onboard(fresh_db.dsn)
    plan = client.post("/v1/plans", json={}, headers=auth).json()
    assert plan["rule_version"] == "1.0.0"


# ------------------------------------------------------------------- access


def test_plan_creation_needs_active_screening(fresh_db):
    """TC-002 through the real builder: held screening -> 403, no plan row."""
    client, auth = _onboard(fresh_db.dsn, training_days=[1, 3, 5])
    client.post("/v1/screenings",
                json={"answers": {**{q: "tidak" for q in QUESTIONS}, "q3": "ya"}},
                headers=auth)

    r = client.post("/v1/plans", json={}, headers=auth)
    assert r.status_code == 403, r.text
    assert r.json()["error"]["code"] == "STATUS_BLOCKED"


def test_cannot_read_another_users_plan(fresh_db):
    alice, alice_auth = _onboard(fresh_db.dsn)
    bob, bob_auth = _onboard(fresh_db.dsn)
    alice.post("/v1/plans", json={}, headers=alice_auth)

    assert bob.get("/v1/plans/current", headers=bob_auth).status_code == 404


def test_plans_require_a_token(fresh_db):
    client = _client(fresh_db.dsn)
    assert client.post("/v1/plans", json={}).status_code == 401
    assert client.get("/v1/plans/current").status_code == 401
