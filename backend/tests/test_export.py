"""T-052: JSON export, consent withdrawal, and objections (FR-014, PDP-013/014, TC-014)."""

from __future__ import annotations

import datetime as dt
import secrets
import time
import uuid

import jwt
import psycopg
import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app

SECRET = secrets.token_bytes(32)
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


def _client(dsn: str) -> TestClient:
    return TestClient(
        create_app(
            settings=Settings(
                auth_keys={KID: SECRET},
                auth_algorithms=["HS256"],
                database_url=dsn,
            )
        ),
        raise_server_exceptions=False,
    )


def _auth(user_id: uuid.UUID) -> dict[str, str]:
    token = jwt.encode(
        {"sub": str(user_id), "iat": NOW, "exp": NOW + 3600},
        SECRET,
        algorithm="HS256",
        headers={"kid": KID},
    )
    return {"Authorization": f"Bearer {token}"}


def _onboard_full(dsn: str, weight: float = 70.0) -> tuple[TestClient, dict[str, str], uuid.UUID]:
    user_id = uuid.uuid4()
    reviewer_id = uuid.uuid4()
    with psycopg.connect(dsn, autocommit=True) as conn:
        conn.execute(
            "insert into users (id, birth_date, role) values (%s, '1990-01-01', 'reviewer') "
            "on conflict (id) do nothing",
            (reviewer_id,),
        )
        conn.execute(
            "insert into exercises ("
            "id, name_id, instructions_id, pattern, primary_muscle, secondary_muscles, "
            "equipment, level, excluded_areas, source, reviewed_by, reviewed_at"
            ") values ('squat_goblet', 'Goblet Squat', 'Jongkok.', 'squat', 'quadriceps', '{}', "
            "'dumbbell', 'pemula', '{}', 'test', %s, '2026-12-01T00:00:00Z') "
            "on conflict (id) do nothing",
            (reviewer_id,),
        )
    client = _client(dsn)
    headers = _auth(user_id)
    client.post("/v1/age-check", json={"birth_date": "1998-06-01"}, headers=headers)
    for purpose in ("service", "cross_border"):
        client.post(
            "/v1/consents", json={"purpose": purpose, "doc_version": "2026-12-01"}, headers=headers
        )
    client.post(
        "/v1/screenings", json={"answers": {q: "tidak" for q in QUESTIONS}}, headers=headers
    )
    client.put(
        "/v1/profile",
        json={
            "sex_bmr": "pria", "height_cm": 170, "weight_kg": weight,
            "work_activity": "duduk", "recently_active": True, "experience_months": 0,
            "goal": "naik_otot", "training_days": [1, 3, 5], "session_minutes": 60,
            "equipment": ["dumbbell"], "injuries": [],
            "allergies": [], "diet_pattern": "bebas", "food_budget_idr": 30000,
        },
        headers=headers,
    )
    client.post(
        "/v1/logs/sync",
        json={
            "sessions": [{
                "client_id": str(uuid.uuid4()),
                "performed_at": "2026-12-29T17:00:00+07:00",
                "sets": [{
                    "client_id": str(uuid.uuid4()),
                    "exercise_id": "squat_goblet",
                    "set_no": 1,
                    "load_kg": 20.0,
                    "reps": 12,
                    "rir": 2,
                }],
            }]
        },
        headers=headers,
    )
    return client, headers, user_id


def test_tc_014_export_returns_owners_profile_plans_and_logs_only(fresh_db):
    client_a, headers_a, user_a = _onboard_full(fresh_db.dsn, weight=70.0)
    _client_b, _headers_b, user_b = _onboard_full(fresh_db.dsn, weight=95.0)

    r = client_a.get("/v1/export", headers=headers_a)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["user"]["id"] == str(user_a)
    assert body["profile"]["onboarding_weight_kg"] == 70.0
    assert len(body["workout_sessions"]) == 1
    assert len(body["workout_logs"]) == 1
    # Must never leak user B's id or weight
    serialized = str(body)
    assert str(user_b) not in serialized
    assert "95.0" not in serialized


def test_pdp_013_withdraw_consent_and_pdp_014_objections(fresh_db):
    client, headers, _user_id = _onboard_full(fresh_db.dsn)

    consents = client.get("/v1/consents", headers=headers).json()["consents"]
    cb = next(c for c in consents if c["purpose"] == "cross_border")

    w = client.post(f"/v1/consents/{cb['id']}/withdraw", headers=headers)
    assert w.status_code == 200, w.text
    assert w.json()["withdrawn_at"] is not None

    # After withdrawing cross_border, health gate closes (403), but export still works (PDP-013).
    assert client.put("/v1/body-metrics", json={}, headers=headers).status_code == 405
    assert client.get("/v1/body-metrics", headers=headers).status_code == 403
    assert client.get("/v1/export", headers=headers).status_code == 200

    # PDP-014: submit objection to automated processing and list own objections.
    obj = client.post(
        "/v1/objections",
        json={
            "subject": "target kalori otomatis",
            "reason": "Saya ingin penjelasan langsung dari tenaga manusia.",
        },
        headers=headers,
    )
    assert obj.status_code == 201, obj.text
    assert obj.json()["status"] == "diterima"

    listed = client.get("/v1/objections", headers=headers)
    assert listed.status_code == 200, listed.text
    assert len(listed.json()["items"]) == 1
    assert listed.json()["items"][0]["subject"] == "target kalori otomatis"

    # Cross-user isolation on objections
    _c2, h2, _u2 = _onboard_full(fresh_db.dsn, weight=62.0)
    assert _c2.get("/v1/objections", headers=h2).json()["items"] == []
