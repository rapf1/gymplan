"""T-023 over the API: deload, queue, adherence, re-screening (FR-112/114/116, SAFE-013)."""

from __future__ import annotations

import datetime as dt
import time
import uuid

import jwt
import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app

SECRET = b"queue-api-secret-0123456789abcdef"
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


def _setup(dsn):
    user_id = uuid.uuid4()
    client = _client(dsn)
    token = jwt.encode({"sub": str(user_id), "iat": NOW, "exp": NOW + 3600},
                       SECRET, algorithm="HS256", headers={"kid": KID})
    auth = {"Authorization": f"Bearer {token}"}
    client.post("/v1/age-check", json={"birth_date": "1999-06-29"}, headers=auth)
    for purpose in ("service", "cross_border"):
        client.post("/v1/consents", json={"purpose": purpose, "doc_version": "2026-12-01"},
                    headers=auth)
    client.post("/v1/screenings", json={"answers": {q: "tidak" for q in QUESTIONS}},
                headers=auth)
    client.put("/v1/profile", json={
        "sex_bmr": "pria", "height_cm": 170, "weight_kg": 60.0,
        "work_activity": "duduk", "recently_active": True, "experience_months": 0,
        "goal": "naik_otot", "training_days": [1, 3, 5], "session_minutes": 60,
        "equipment": ["dumbbell"], "injuries": [], "allergies": [],
        "diet_pattern": "bebas", "food_budget_idr": 30000,
    }, headers=auth)
    return client, auth


# ------------------------------------------------------------------ FR-112


def test_deload_trigger_after_seven_work_weeks(fresh_db):
    """FR-112 as written: seven consecutive weeks."""
    client, auth = _setup(fresh_db.dsn)
    r = client.post("/v1/planning/deload-check",
                    json={"consecutive_weeks": 7, "e1rm_dropping": False}, headers=auth)
    assert r.status_code == 200, r.text
    assert r.json()["needs_deload"] is True

    r6 = client.post("/v1/planning/deload-check",
                     json={"consecutive_weeks": 6, "e1rm_dropping": False}, headers=auth)
    assert r6.json()["needs_deload"] is False


def test_deload_week_halves_sets_and_raises_rir(fresh_db):
    """FR-112: half the sets rounded up, load unchanged, RIR + 1."""
    client, auth = _setup(fresh_db.dsn)
    r = client.post("/v1/planning/deload-week", json={
        "load": 60.0,
        "items": [
            {"exercise_id": "squat", "sets": 3, "rir_min": 2},
            {"exercise_id": "bench", "sets": 4, "rir_min": 1},
        ],
    }, headers=auth)
    assert r.status_code == 200, r.text
    items = r.json()["items"]
    assert [i["sets"] for i in items] == [2, 2]
    assert [i["rir_min"] for i in items] == [3, 2]
    assert r.json()["deload"] is True


def test_measurement_week_avoids_the_deload(fresh_db):
    """Week 8 is FR-112's deload, so the L3 endpoint moves to week 7."""
    client, auth = _setup(fresh_db.dsn)
    r = client.post("/v1/planning/measurement-week",
                    json={"study_weeks": 8}, headers=auth)
    assert r.status_code == 200, r.text
    assert r.json()["week"] == 7
    assert r.json()["is_deload"] is False


def test_safe_013_inactive_users_start_with_higher_rir(fresh_db):
    client, auth = _setup(fresh_db.dsn)
    r = client.post("/v1/planning/initial-rir",
                    json={"recently_active": False, "week": 1}, headers=auth)
    assert r.status_code == 200, r.text
    assert r.json()["rir_min"] == 3


# ------------------------------------------------------------------ FR-114


def test_missed_session_stays_at_the_front_of_the_queue(fresh_db):
    client, auth = _setup(fresh_db.dsn)
    r = client.post("/v1/planning/next-session",
                    json={"queue": ["full_a", "full_b", "full_c"],
                          "completed": ["full_a", "full_c"]}, headers=auth)
    assert r.status_code == 200, r.text
    assert r.json()["next"] == "full_b"


# ------------------------------------------------------------------ FR-116


def test_adherence_ratio(fresh_db):
    client, auth = _setup(fresh_db.dsn)
    r = client.post("/v1/planning/adherence",
                    json={"completed": 3, "planned": 4}, headers=auth)
    assert r.status_code == 200, r.text
    assert r.json()["adherence"] == 0.75


def test_reschedule_does_not_shrink_the_denominator(fresh_db):
    client, auth = _setup(fresh_db.dsn)
    r = client.post("/v1/planning/adherence",
                    json={"completed": 1, "planned": 2, "rescheduled": 1}, headers=auth)
    assert r.status_code == 200, r.text
    assert r.json()["adherence"] == 0.5


# ------------------------------------------------------------ SAFE-004 API


def test_rescreening_uses_training_gap(fresh_db):
    """SAFE-004: a >90 day training gap triggers re-screening, not screening age."""
    client, auth = _setup(fresh_db.dsn)
    r = client.post("/v1/planning/rescreening", json={
        "last_screened_on": "2026-11-29",
        "days_since_last_training": 120,
        "new_symptom": False,
    }, headers=auth)
    assert r.status_code == 200, r.text
    assert r.json()["needs_rescreening"] is True


def test_planning_endpoints_require_a_token(fresh_db):
    client = _client(fresh_db.dsn)
    assert client.post("/v1/planning/adherence",
                       json={"completed": 1, "planned": 1}).status_code == 401
