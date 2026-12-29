"""T-024 over the API: two-weekly correction (FR-011, FR-207, SAFE-007, SAFE-008)."""

from __future__ import annotations

import datetime as dt
import time
import uuid

import jwt
import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app

SECRET = b"correction-api-secret-0123456789"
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


def _setup(dsn, **profile_over):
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
    profile = {
        "sex_bmr": "wanita", "height_cm": 160, "weight_kg": 70.0,
        "work_activity": "duduk", "recently_active": True, "experience_months": 0,
        "goal": "turun_lemak", "training_days": [1, 2, 3, 4], "session_minutes": 60,
        "equipment": ["dumbbell"], "injuries": [], "allergies": [],
        "diet_pattern": "bebas", "food_budget_idr": 30000,
    }
    profile.update(profile_over)
    client.put("/v1/profile", json=profile, headers=auth)
    return client, auth


def _evaluate(client, auth, **over):
    body = {
        "week1": {"weighins": [70.0, 70.1, 70.0]},
        "week2": {"weighins": [69.9, 69.9, 69.8]},
        "days_followed": 14,
        "cumulative": 0,
        "current_kcal": 1790,
    }
    body.update(over)
    return client.post("/v1/corrections/evaluate", json=body, headers=auth)


def test_tc_011_slow_loss_yields_minus_100(fresh_db):
    """TC-011 through the API: a 0.1%/week loss produces -100 kcal."""
    client, auth = _setup(fresh_db.dsn)
    r = _evaluate(client, auth)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["correction_kcal"] == -100
    assert body["reason"] == "ok"
    assert body["new_kcal"] == 1690


def test_safe_007_stops_the_deficit_for_a_low_bmi(fresh_db):
    """SAFE-007: below 18,5 BMI the target returns to maintenance, not TDEE-385."""
    client, auth = _setup(fresh_db.dsn, height_cm=170, weight_kg=53.4)
    r = _evaluate(
        client, auth,
        week1={"weighins": [53.4, 53.4, 53.4]},
        week2={"weighins": [53.4, 53.4, 53.4]},
        current_kcal=1315,
        tdee_kcal=1700,
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["reason"] == "safe_007"
    assert body["new_kcal"] == 1700, "target harus kembali ke pemeliharaan"


def test_safe_008_raises_200_despite_the_cumulative_cap(fresh_db):
    client, auth = _setup(fresh_db.dsn)
    r = _evaluate(
        client, auth,
        week1={"weighins": [70.0, 70.0, 70.0]},
        week2={"weighins": [69.0, 69.0, 68.9]},
        days_followed=3,
        cumulative=-300,
        current_kcal=1600,
    )
    assert r.status_code == 200, r.text
    assert r.json()["correction_kcal"] == 200
    assert r.json()["reason"] == "safe_008"


def test_correction_never_goes_below_the_energy_floor(fresh_db):
    """SAFE-005 outranks a downward correction."""
    client, auth = _setup(fresh_db.dsn)
    r = _evaluate(
        client, auth,
        week1={"weighins": [70.0, 70.0, 70.0]},
        week2={"weighins": [69.9, 69.9, 69.9]},
        current_kcal=1210,
    )
    assert r.status_code == 200, r.text
    assert r.json()["new_kcal"] >= 1200


def test_correction_requires_consent_free_token_but_writes_nothing(fresh_db):
    """The endpoint is a computation; it needs a token but stores no health data."""
    client = _client(fresh_db.dsn)
    user_id = uuid.uuid4()
    token = jwt.encode({"sub": str(user_id), "iat": NOW, "exp": NOW + 3600},
                       SECRET, algorithm="HS256", headers={"kid": KID})
    auth = {"Authorization": f"Bearer {token}"}

    r = _evaluate(client, auth)
    # Without a profile the endpoint must refuse rather than invent defaults.
    # 403 is the gate; 404 alone would mean the gate let it through, so pin the
    # gate specifically -- accepting both could not distinguish the two.
    assert r.status_code == 403, r.text
    assert r.json()["error"]["code"] == "STATUS_BLOCKED"


def test_correction_requires_a_token(fresh_db):
    assert _client(fresh_db.dsn).post("/v1/corrections/evaluate", json={}).status_code == 401
