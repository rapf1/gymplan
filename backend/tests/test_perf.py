"""T-061 backend performance check: plan generation p95 <= 2.0 s (NFR-001)."""

from __future__ import annotations

import datetime as dt
import math
import secrets
import time
import uuid

import jwt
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


def test_nfr_001_plan_generation_p95_under_2_seconds(fresh_db):
    client = TestClient(
        create_app(
            settings=Settings(
                auth_keys={KID: SECRET},
                auth_algorithms=["HS256"],
                database_url=fresh_db.dsn,
            )
        ),
        raise_server_exceptions=False,
    )
    user_id = uuid.uuid4()
    token = jwt.encode(
        {"sub": str(user_id), "iat": NOW, "exp": NOW + 3600},
        SECRET,
        algorithm="HS256",
        headers={"kid": KID},
    )
    headers = {"Authorization": f"Bearer {token}"}
    assert client.post(
        "/v1/age-check", json={"birth_date": "1998-06-01"}, headers=headers
    ).status_code == 200
    for p in ("service", "cross_border"):
        assert client.post(
            "/v1/consents", json={"purpose": p, "doc_version": "2026-12-01"}, headers=headers
        ).status_code == 201
    assert client.post(
        "/v1/screenings", json={"answers": {q: "tidak" for q in QUESTIONS}}, headers=headers
    ).status_code == 201
    assert client.put(
        "/v1/profile",
        json={
            "sex_bmr": "pria", "height_cm": 170, "weight_kg": 70.0,
            "work_activity": "duduk", "recently_active": True, "experience_months": 0,
            "goal": "naik_otot", "training_days": [1, 3, 5], "session_minutes": 60,
            "equipment": ["dumbbell"], "injuries": [],
            "allergies": [], "diet_pattern": "bebas", "food_budget_idr": 30000,
        },
        headers=headers,
    ).status_code == 200

    timings: list[float] = []
    for _ in range(30):
        t0 = time.perf_counter()
        r = client.post("/v1/plans", json={}, headers=headers)
        timings.append(time.perf_counter() - t0)
        assert r.status_code == 201, r.text

    timings.sort()
    p95 = timings[max(0, math.ceil(0.95 * len(timings)) - 1)]
    assert p95 <= 2.0, f"p95 {p95:.3f}s exceeds NFR-001 2.0s budget"
