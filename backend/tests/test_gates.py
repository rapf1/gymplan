"""Health-data writes must require consent and an age-check (FR-001, SAFE-001).

Found in independent review of M1: only POST /v1/screenings enforced the consent
gate, so PUT /v1/profile and POST /v1/clearances would accept health data from a
user who never consented or never passed the age check.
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

SECRET = b"gate-test-secret-0123456789abcdef0"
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


def _profile_body(**over):
    body = {
        "sex_bmr": "wanita", "height_cm": 160, "weight_kg": 70.0,
        "work_activity": "duduk", "recently_active": True, "experience_months": 0,
        "goal": "turun_lemak", "training_days": [1, 3, 5, 6], "session_minutes": 60,
        "equipment": ["dumbbell"], "injuries": [], "allergies": [],
        "diet_pattern": "bebas", "food_budget_idr": 30000,
    }
    body.update(over)
    return body


def _count(dsn, table):
    import psycopg

    with psycopg.connect(dsn, autocommit=True) as conn:
        return conn.execute(f"select count(*) from {table}").fetchone()[0]


def test_profile_write_requires_consent(fresh_db):
    """FR-001: no health profile without both health consents."""
    user_id = uuid.uuid4()
    dsn = fresh_db.dsn
    client = _client(dsn)
    auth = {"Authorization": f"Bearer {_token(user_id)}"}

    r = client.put("/v1/profile", json=_profile_body(), headers=auth)
    assert r.status_code == 403, r.text
    assert r.json()["error"]["code"] == "STATUS_BLOCKED"
    assert _count(dsn, "profiles") == 0, "profil kesehatan tersimpan tanpa persetujuan"
    assert _count(dsn, "injuries") == 0


def test_profile_write_requires_age_check(fresh_db):
    """SAFE-001: age_gate itself must block, independent of the consent gate.

    Deleting the users row is not a valid way to test this: consents cascade
    with it, so the 403 would come from the consent gate and prove nothing. The
    row is kept and its birth date is nulled instead, which is exactly the state
    migration 0003 made possible (consented, age never checked).
    """
    user_id = uuid.uuid4()
    dsn = fresh_db.dsn
    client = _client(dsn)
    auth = {"Authorization": f"Bearer {_token(user_id)}"}

    assert client.post("/v1/age-check", json={"birth_date": "2000-01-01"},
                       headers=auth).json()["eligible"] is True
    for purpose in ("service", "cross_border"):
        assert client.post("/v1/consents",
                           json={"purpose": purpose, "doc_version": "2026-12-01"},
                           headers=auth).status_code == 201

    # Age never validated: the users row survives, its birth date does not.
    import psycopg

    with psycopg.connect(dsn, autocommit=True) as conn:
        conn.execute("update users set birth_date = null where id = %s", (user_id,))
        still_consented = conn.execute(
            "select count(*) from consents where user_id = %s and withdrawn_at is null",
            (user_id,),
        ).fetchone()[0]
    assert still_consented == 2, "prasyarat test: persetujuan harus masih aktif"

    r = client.put("/v1/profile", json=_profile_body(), headers=auth)
    assert r.status_code == 403, f"harus 403, bukan 500/201: {r.text}"
    assert r.json()["error"]["code"] == "STATUS_BLOCKED"
    # The message must name the age check: the consent gate raises the same code
    # and status, so without this the test cannot tell which gate blocked. With
    # consent still active (asserted above), a consent-gate message here would
    # mean age_gate had been skipped.
    assert "Cek usia" in r.json()["error"]["message"]
    assert _count(dsn, "profiles") == 0


def test_profile_write_succeeds_after_age_and_consent(fresh_db):
    """The gate opens for a properly onboarded adult."""
    user_id = uuid.uuid4()
    dsn = fresh_db.dsn
    client = _client(dsn)
    auth = {"Authorization": f"Bearer {_token(user_id)}"}

    assert client.post("/v1/age-check", json={"birth_date": "1999-06-29"},
                       headers=auth).json()["eligible"] is True
    for purpose in ("service", "cross_border"):
        client.post("/v1/consents", json={"purpose": purpose, "doc_version": "2026-12-01"},
                    headers=auth)

    r = client.put("/v1/profile", json=_profile_body(), headers=auth)
    assert r.status_code == 200, r.text
    assert _count(dsn, "profiles") == 1


def test_clearance_requires_age_and_consent(fresh_db):
    """POST /v1/clearances also writes health data, so it needs both gates."""
    user_id = uuid.uuid4()
    dsn = fresh_db.dsn
    client = _client(dsn)
    auth = {"Authorization": f"Bearer {_token(user_id)}"}

    r = client.post("/v1/clearances",
                    json={"screening_id": str(uuid.uuid4()), "cleared_on": "2026-12-01"},
                    headers=auth)
    assert r.status_code == 403, r.text
    assert r.json()["error"]["code"] == "STATUS_BLOCKED"
    assert _count(dsn, "clearances") == 0


def test_current_plan_requires_age_and_consent(fresh_db):
    """GET /v1/plans/current exposes training plan data and must be gated."""
    user_id = uuid.uuid4()
    client = _client(fresh_db.dsn)
    auth = {"Authorization": f"Bearer {_token(user_id)}"}

    r = client.get("/v1/plans/current", headers=auth)
    assert r.status_code == 403, r.text
    assert r.json()["error"]["code"] == "STATUS_BLOCKED"
