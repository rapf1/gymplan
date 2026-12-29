"""T-022: progression over the API (FR-106..FR-111, SAFE-009, SAFE-010).

The domain rules already exist and are unit-tested; this wires them to a route
so the rules can actually be used. SAFE-009 is the important one: at most one
load increase per exercise per week, enforced by the server rather than trusted
to the client.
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

SECRET = b"progression-api-secret-0123456789"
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


def _setup(dsn):
    user_id = uuid.uuid4()
    client = _client(dsn)
    auth = {"Authorization": f"Bearer {_token(user_id)}"}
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


def _next_load(client, auth, history, **over):
    body = {"exercise_id": "squat_goblet", "history": history, "step_kg": 2.0,
            "rep_high": 12, "rir_min": 2}
    body.update(over)
    return client.post("/v1/progression/next-load", json=body, headers=auth)


def test_next_load_raises_when_every_set_hits_the_top(fresh_db):
    """FR-107: all sets at the rep ceiling on target RIR -> one step up."""
    client, auth = _setup(fresh_db.dsn)
    r = _next_load(client, auth, [
        {"load": 20.0, "reps": [12, 12, 12], "rir": [2, 2, 2], "week": 1},
    ])
    assert r.status_code == 200, r.text
    assert r.json()["load_kg"] == 22.0


def test_safe_009_second_increase_in_the_same_week_is_refused(fresh_db):
    """SAFE-009: the server holds the load once a week has already raised it."""
    client, auth = _setup(fresh_db.dsn)
    r = _next_load(client, auth, [
        {"load": 20.0, "reps": [12, 12, 12], "rir": [2, 2, 2], "week": 1},
        {"load": 22.0, "reps": [12, 12, 12], "rir": [2, 2, 2], "week": 1},
    ])
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["load_kg"] == 22.0, "kenaikan kedua dalam seminggu harus ditahan"
    assert body["blocked_by"] == "safe_009"


def test_large_step_raises_reps_before_load(fresh_db):
    """FR-107: a step above 10% raises the rep ceiling instead of the load."""
    client, auth = _setup(fresh_db.dsn)
    r = _next_load(client, auth, [
        {"load": 10.0, "reps": [12, 12, 12], "rir": [2, 2, 2], "week": 1},
    ], step_kg=2.0)
    assert r.status_code == 200, r.text
    assert r.json()["load_kg"] == 10.0
    assert r.json()["rep_high"] == 17


def test_load_is_rounded_down_to_the_equipment_step(fresh_db):
    """FR-110: never round a prescribed load up."""
    client, auth = _setup(fresh_db.dsn)
    r = _next_load(client, auth, [
        {"load": 50.0, "reps": [12, 12, 12], "rir": [2, 2, 2], "week": 1},
    ], step_kg=2.5)
    assert r.status_code == 200, r.text
    assert r.json()["load_kg"] % 2.5 == 0


def test_safe_010_weekly_volume_cap(fresh_db):
    """SAFE-010: a muscle may gain at most 2 sets per week."""
    client, auth = _setup(fresh_db.dsn)
    r = client.post("/v1/progression/weekly-sets",
                    json={"previous_week_sets": 6, "target": 12}, headers=auth)
    assert r.status_code == 200, r.text
    assert r.json()["allowed_sets"] == 8


def test_progression_requires_a_token(fresh_db):
    """Progression is a pure computation on caller-supplied history.

    It writes no rows, so it needs authentication but not the health-data gates:
    a list of loads is not health data stored by us. The test pins that
    intentionally, so nobody later "fixes" it by demanding consent and breaks
    offline use.
    """
    client = _client(fresh_db.dsn)
    body = {"exercise_id": "x", "history": [], "step_kg": 2.0, "rep_high": 12, "rir_min": 2}
    assert client.post("/v1/progression/next-load", json=body).status_code == 401

    user_id = uuid.uuid4()
    auth = {"Authorization": f"Bearer {_token(user_id)}"}
    r = client.post("/v1/progression/next-load", json=body, headers=auth)
    assert r.status_code == 200, r.text
    assert r.json()["load_kg"] is None


def test_empty_history_returns_nothing_to_prescribe(fresh_db):
    client, auth = _setup(fresh_db.dsn)
    r = _next_load(client, auth, [])
    assert r.status_code == 200, r.text
    assert r.json()["load_kg"] is None
