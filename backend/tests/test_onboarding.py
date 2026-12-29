"""End-to-end onboarding from an empty database (PRD B order).

PRD B order is: consent, then age, then screening, then body data and
preferences. This test starts from a completely empty database -- no `users`
row inserted by hand -- and walks that order through the real API, because a
hand-inserted row hides ordering bugs (the FK from consents to users, and the
NOT NULL birth_date, both force the real order to work on its own).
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

SECRET = b"onboarding-test-secret-0123456789"
KID = "test"
NOW = int(time.time())
PINNED_TODAY = dt.date(2026, 12, 29)
QUESTIONS = [f"q{i}" for i in range(1, 11)]

TABLES = ("users", "consents", "screenings", "clearances", "profiles",
          "injuries", "body_metrics", "plans", "plan_sessions", "plan_items")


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


def _counts(dsn) -> dict[str, int]:
    import psycopg

    with psycopg.connect(dsn, autocommit=True) as conn:
        return {t: conn.execute(f"select count(*) from {t}").fetchone()[0] for t in TABLES}


def _profile_body(**over):
    body = {
        "sex_bmr": "wanita", "height_cm": 160, "weight_kg": 70.0,
        "work_activity": "duduk", "recently_active": True, "experience_months": 0,
        "goal": "turun_lemak", "training_days": [1, 2, 3, 4], "session_minutes": 60,
        "equipment": ["dumbbell", "bangku"], "injuries": [],
        "allergies": [], "diet_pattern": "bebas", "food_budget_idr": 30000,
    }
    body.update(over)
    return body


def test_onboarding_consents_then_age_then_screening_then_profile(fresh_db):
    """PRD B order works from an empty database, with no hand-inserted users row.

    Consent comes first (FR-001), which needs the users row the age check
    creates, so the two together must establish the row without any fixture
    help. A refused age must still store nothing (SAFE-001).
    """
    dsn = fresh_db.dsn
    user_id = uuid.uuid4()
    client = _client(dsn)
    auth = {"Authorization": f"Bearer {_token(user_id)}"}

    assert _counts(dsn) == dict.fromkeys(TABLES, 0), "database harus kosong di awal"

    # 1. Consent (FR-001) before the age check. This must succeed: PRD B puts
    #    consent first, and migration 0003 lets the bare users row exist without
    #    a birth date. Requiring exactly 201 is what makes this a real test of
    #    the 'consent first' path (an earlier version accepted 400/403 too, so
    #    it could not have failed when that path broke).
    r = client.post("/v1/consents", json={"purpose": "service", "doc_version": "2026-12-01"},
                    headers=auth)
    assert r.status_code == 201, f"persetujuan sebelum cek usia harus berhasil: {r.text}"
    consents_after_first = _counts(dsn)["consents"]
    assert consents_after_first == 1, "baris persetujuan tidak tertulis"

    # 2. Age check (SAFE-001).
    age = client.post("/v1/age-check", json={"birth_date": "1999-06-29"}, headers=auth)
    assert age.status_code == 200, age.text
    assert age.json()["eligible"] is True

    import psycopg

    with psycopg.connect(dsn, autocommit=True) as conn:
        stored = conn.execute(
            "select birth_date from users where id = %s", (user_id,)
        ).fetchone()
    assert stored is not None and stored[0] == dt.date(1999, 6, 29), (
        "tanggal lahir tersimpan harus tanggal asli, bukan placeholder"
    )

    # 3. Both health consents, counted exactly (the earlier `>=` could never
    #    fail and so could not catch a missing write).
    for purpose in ("service", "cross_border"):
        c = client.post("/v1/consents",
                        json={"purpose": purpose, "doc_version": "2026-12-01"}, headers=auth)
        assert c.status_code == 201, c.text
    assert _counts(dsn)["consents"] == 3, "dua persetujuan kesehatan tidak tertulis"

    # 4. Screening (FR-002).
    s = client.post("/v1/screenings",
                    json={"answers": {q: "tidak" for q in QUESTIONS}}, headers=auth)
    assert s.status_code == 201, s.text
    assert s.json()["training_status"] == "aktif"

    # 5. Profile and preferences (PRD B).
    p = client.put("/v1/profile", json=_profile_body(), headers=auth)
    assert p.status_code == 200, p.text

    # 6. A plan can now be built, and a nutrition target exists.
    plan = client.post("/v1/plans", json={}, headers=auth)
    assert plan.status_code == 201, plan.text
    target = client.get("/v1/nutrition/target", headers=auth)
    assert target.status_code == 200, target.text


def test_refused_age_stores_nothing_even_after_consent_attempt(fresh_db):
    """SAFE-001: a refused age must leave no *health* data behind.

    A consented-then-refused user keeps a ``users`` row with no birth date and
    the consent row itself: consent is the legal record that they were asked,
    and consents.user_id has a foreign key to users, so the row cannot simply be
    dropped. SAFE-001's subject is the health data, so every health table must
    be empty and the birth date must be absent -- the age was never accepted.
    """
    dsn = fresh_db.dsn
    user_id = uuid.uuid4()
    client = _client(dsn)
    auth = {"Authorization": f"Bearer {_token(user_id)}"}

    client.post("/v1/consents", json={"purpose": "service", "doc_version": "2026-12-01"},
                headers=auth)

    refused = client.post("/v1/age-check", json={"birth_date": "1965-12-28"}, headers=auth)
    assert refused.status_code == 200
    assert refused.json()["eligible"] is False

    counts = _counts(dsn)
    for table in ("screenings", "clearances", "profiles", "injuries", "body_metrics",
                  "plans", "plan_sessions", "plan_items"):
        assert counts[table] == 0, f"{table} menyimpan data kesehatan untuk usia yang ditolak"

    import psycopg

    with psycopg.connect(dsn, autocommit=True) as conn:
        stored = conn.execute(
            "select birth_date from users where id = %s", (user_id,)
        ).fetchone()
    # The date of birth is what SAFE-001 refuses to keep: it was never accepted.
    assert stored is None or stored[0] is None, "tanggal lahir usia ditolak tersimpan"


def test_profile_before_age_is_refused_not_a_500(fresh_db):
    """SAFE-001 over the API: skipping the age check must not create a profile."""
    dsn = fresh_db.dsn
    client = _client(dsn)
    auth = {"Authorization": f"Bearer {_token(uuid.uuid4())}"}

    r = client.put("/v1/profile", json=_profile_body(), headers=auth)
    assert r.status_code == 403, r.text
    assert r.json()["error"]["code"] == "STATUS_BLOCKED"
    assert _counts(dsn)["profiles"] == 0
