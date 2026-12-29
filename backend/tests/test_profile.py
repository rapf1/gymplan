"""T-015: onboarding profile (PRD B).

Every field range in PRD section B must be enforced and named on rejection, so
the client can highlight the offending input (PRD B: "Nilai di luar rentang
ditolak dengan pesan yang menyebut field dan rentangnya").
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

SECRET = b"profile-test-secret-0123456789abcd"
KID = "test"
NOW = int(time.time())
PINNED_TODAY = dt.date(2026, 12, 29)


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
    client.post("/v1/age-check", json={"birth_date": "2000-01-01"}, headers=auth)
    for purpose in ("service", "cross_border"):
        client.post("/v1/consents", json={"purpose": purpose, "doc_version": "2026-12-01"},
                    headers=auth)
    return client, auth


def _valid_profile(**over):
    """A profile that is valid on every PRD B range."""
    body = {
        "sex_bmr": "wanita",
        "height_cm": 160,
        "weight_kg": 70.0,
        "work_activity": "duduk",
        "recently_active": True,
        "experience_months": 0,
        "goal": "turun_lemak",
        "training_days": [1, 3, 5, 6],
        "session_minutes": 60,
        "equipment": ["dumbbell", "bangku"],
        "injuries": [],
        "allergies": ["udang dan kerang"],
        "diet_pattern": "bebas",
        "food_budget_idr": 30000,
    }
    body.update(over)
    return body


# ------------------------------------------------------------------ happy path


def test_valid_profile_is_saved_and_read_back(fresh_db):
    client, auth = _setup(fresh_db.dsn)
    r = client.put("/v1/profile", json=_valid_profile(), headers=auth)
    assert r.status_code == 200, r.text

    got = client.get("/v1/profile", headers=auth).json()
    assert got["sex_bmr"] == "wanita"
    assert got["height_cm"] == 160
    assert got["training_days"] == [1, 3, 5, 6]
    assert got["allergies"] == ["udang dan kerang"]


# ------------------------------------------- PRD B: out of range names the field


@pytest.mark.parametrize("field, value", [
    ("height_cm", 129), ("height_cm", 221),
    ("weight_kg", 34.9), ("weight_kg", 250.1),
    ("experience_months", -1), ("experience_months", 601),
    ("session_minutes", 50),
    ("food_budget_idr", 14999), ("food_budget_idr", 500001),
    ("sex_bmr", "lainnya"),
    ("work_activity", "tidur"),
    ("goal", "bugar"),
    ("diet_pattern", "keto"),
])
def test_out_of_range_names_the_field(fresh_db, field, value):
    """PRD B: rejection must name the field so the client can highlight it."""
    client, auth = _setup(fresh_db.dsn)
    r = client.put("/v1/profile", json=_valid_profile(**{field: value}), headers=auth)
    assert r.status_code == 400, f"{field}={value} -> {r.text}"
    err = r.json()["error"]
    assert err["code"] == "INVALID_FIELD"
    assert err["field"] == field


@pytest.mark.parametrize("days", [[], [1], list(range(1, 8))])
def test_training_days_must_be_2_to_6(fresh_db, days):
    client, auth = _setup(fresh_db.dsn)
    r = client.put("/v1/profile", json=_valid_profile(training_days=days), headers=auth)
    assert r.status_code == 400, r.text
    assert r.json()["error"]["field"] == "training_days"


def test_equipment_must_be_known(fresh_db):
    client, auth = _setup(fresh_db.dsn)
    r = client.put("/v1/profile", json=_valid_profile(equipment=["sepeda"]), headers=auth)
    assert r.status_code == 400, r.text
    assert r.json()["error"]["field"] == "equipment"


def test_weight_one_decimal_place(fresh_db):
    """PRD B: weight is a 1-decimal value; 70.45 must not be silently rounded."""
    client, auth = _setup(fresh_db.dsn)
    r = client.put("/v1/profile", json=_valid_profile(weight_kg=70.45), headers=auth)
    assert r.status_code == 400, r.text
    assert r.json()["error"]["field"] == "weight_kg"


# ------------------------------------------------------------------ injuries


def test_injury_area_and_status_are_validated(fresh_db):
    client, auth = _setup(fresh_db.dsn)
    ok = client.put("/v1/profile",
                    json=_valid_profile(injuries=[{"area": "bahu", "status": "nyeri"}]),
                    headers=auth)
    assert ok.status_code == 200, ok.text

    bad_area = client.put("/v1/profile",
                          json=_valid_profile(injuries=[{"area": "ekor", "status": "nyeri"}]),
                          headers=auth)
    assert bad_area.status_code == 400
    assert bad_area.json()["error"]["field"] == "injuries"

    bad_status = client.put("/v1/profile",
                            json=_valid_profile(injuries=[{"area": "bahu", "status": "kadang"}]),
                            headers=auth)
    assert bad_status.status_code == 400
    assert bad_status.json()["error"]["field"] == "injuries"


def test_injuries_are_replaced_not_appended(fresh_db):
    """PUT is a full replace, so removing an injury must remove the row."""
    client, auth = _setup(fresh_db.dsn)
    client.put("/v1/profile",
               json=_valid_profile(injuries=[{"area": "bahu", "status": "nyeri"}]),
               headers=auth)
    r = client.put("/v1/profile", json=_valid_profile(injuries=[]), headers=auth)
    assert r.status_code == 200
    assert client.get("/v1/profile", headers=auth).json()["injuries"] == []


# ------------------------------------------------------------------- privacy


def test_profile_requires_a_token(fresh_db):
    client = _client(fresh_db.dsn)
    assert client.put("/v1/profile", json=_valid_profile()).status_code == 401
    assert client.get("/v1/profile").status_code == 401


def test_cannot_read_another_users_profile(fresh_db):
    alice, alice_auth = _setup(fresh_db.dsn)
    bob, bob_auth = _setup(fresh_db.dsn)

    assert alice.put("/v1/profile", json=_valid_profile(), headers=alice_auth).status_code == 200
    got = bob.get("/v1/profile", headers=bob_auth)
    assert got.status_code == 404, got.text


def test_profile_values_are_never_logged(fresh_db, caplog):
    """NFR-017: weight and height are health data and must not reach logs."""
    import logging

    client, auth = _setup(fresh_db.dsn)
    logging.getLogger("httpx2").disabled = True
    try:
        with caplog.at_level(logging.DEBUG):
            client.put("/v1/profile", json=_valid_profile(weight_kg=71.3), headers=auth)
    finally:
        logging.getLogger("httpx2").disabled = False

    ours = [r.getMessage() for r in caplog.records if r.name.startswith("gymplan")]
    assert ours
    blob = "\n".join(ours)
    assert "71.3" not in blob
    assert "160" not in blob
