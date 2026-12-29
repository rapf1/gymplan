"""T-040: body weight logging and outlier confirmation (API-14, FR-009, FR-215, SAFE-014).

Covers:
* FR-009: valid weight saves with date and appears in history.
* TC-009 / SAFE-014: nutrition_status == 'tersembunyi' rejects POST and GET.
* TC-015 / FR-215: weight differing > 5% from 7-day average returns 409 CONFIRM_REQUIRED
  until confirmed=true is sent.
"""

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


def _onboard(dsn: str, *, q7: str = "tidak") -> tuple[TestClient, dict[str, str], uuid.UUID]:
    user_id = uuid.uuid4()
    client = _client(dsn)
    headers = _auth(user_id)
    assert client.post(
        "/v1/age-check", json={"birth_date": "1998-06-01"}, headers=headers
    ).status_code == 200
    for purpose in ("service", "cross_border"):
        assert client.post(
            "/v1/consents", json={"purpose": purpose, "doc_version": "2026-12-01"}, headers=headers
        ).status_code == 201
    answers = {q: "tidak" for q in QUESTIONS}
    answers["q7"] = q7
    assert client.post(
        "/v1/screenings", json={"answers": answers}, headers=headers
    ).status_code == 201
    return client, headers, user_id


def test_fr_009_saves_weight_and_returns_in_history(fresh_db):
    client, headers, _user_id = _onboard(fresh_db.dsn)

    r = client.post(
        "/v1/body-metrics",
        json={"measured_on": "2026-12-29", "weight_kg": 70.4, "confirmed": False},
        headers=headers,
    )
    assert r.status_code == 201, r.text
    assert r.json()["measured_on"] == "2026-12-29"
    assert r.json()["weight_kg"] == 70.4

    hist = client.get("/v1/body-metrics", headers=headers)
    assert hist.status_code == 200, hist.text
    assert len(hist.json()["items"]) == 1
    assert hist.json()["items"][0]["weight_kg"] == 70.4


def test_tc_009_hidden_nutrition_status_blocks_body_metrics(fresh_db):
    """TC-009 + SAFE-014: nutrition_status='tersembunyi' refuses API-14 without saving."""
    client, headers, user_id = _onboard(fresh_db.dsn, q7="ya")

    r = client.post(
        "/v1/body-metrics",
        json={"measured_on": "2026-12-29", "weight_kg": 70.0, "confirmed": True},
        headers=headers,
    )
    assert r.status_code == 403, r.text
    assert r.json()["error"]["code"] == "STATUS_BLOCKED"

    hist = client.get("/v1/body-metrics", headers=headers)
    assert hist.status_code == 403, hist.text
    assert hist.json()["error"]["code"] == "STATUS_BLOCKED"

    with psycopg.connect(fresh_db.dsn, autocommit=True) as conn:
        count = conn.execute(
            "select count(*) from body_metrics where user_id = %s", (user_id,)
        ).fetchone()[0]
    assert count == 0


def test_tc_015_outlier_over_5_pct_returns_409_until_confirmed(fresh_db):
    """TC-015 + FR-215: 7-day avg 70.0 kg, new 75.0 kg -> 409 CONFIRM_REQUIRED."""
    client, headers, user_id = _onboard(fresh_db.dsn)

    for day, wt in [("2026-12-25", 70.0), ("2026-12-27", 70.0)]:
        r = client.post(
            "/v1/body-metrics",
            json={"measured_on": day, "weight_kg": wt, "confirmed": False},
            headers=headers,
        )
        assert r.status_code == 201, r.text

    # Exactly 5% (73.5) is NOT > 5% -> allowed without confirmation.
    ok_boundary = client.post(
        "/v1/body-metrics",
        json={"measured_on": "2026-12-28", "weight_kg": 73.5, "confirmed": False},
        headers=headers,
    )
    assert ok_boundary.status_code == 201, ok_boundary.text

    # Test strict >5% against 70.0 avg on a clean date window using a fresh user.
    c2, h2, u2 = _onboard(fresh_db.dsn)
    assert c2.post(
        "/v1/body-metrics",
        json={"measured_on": "2026-12-26", "weight_kg": 70.0, "confirmed": False},
        headers=h2,
    ).status_code == 201

    outlier = c2.post(
        "/v1/body-metrics",
        json={"measured_on": "2026-12-29", "weight_kg": 75.0, "confirmed": False},
        headers=h2,
    )
    assert outlier.status_code == 409, outlier.text
    assert outlier.json()["error"]["code"] == "CONFIRM_REQUIRED"
    assert outlier.json()["error"]["field"] == "weight_kg"

    with psycopg.connect(fresh_db.dsn, autocommit=True) as conn:
        count = conn.execute(
            "select count(*) from body_metrics where user_id = %s", (u2,)
        ).fetchone()[0]
    assert count == 1

    confirmed = c2.post(
        "/v1/body-metrics",
        json={"measured_on": "2026-12-29", "weight_kg": 75.0, "confirmed": True},
        headers=h2,
    )
    assert confirmed.status_code == 201, confirmed.text
    assert confirmed.json()["weight_kg"] == 75.0


def test_body_metrics_validation_rejects_future_bad_decimal_and_range(fresh_db):
    client, headers, _user_id = _onboard(fresh_db.dsn)

    for body in [
        {"measured_on": "2026-12-30", "weight_kg": 70.0},
        {"measured_on": "2026-12-29", "weight_kg": 70.45},
        {"measured_on": "2026-12-29", "weight_kg": 34.9},
        {"measured_on": "2026-12-29", "weight_kg": 250.1},
    ]:
        r = client.post("/v1/body-metrics", json=body, headers=headers)
        assert r.status_code == 400, f"{body}: {r.text}"
        assert r.json()["error"]["code"] == "INVALID_FIELD"
