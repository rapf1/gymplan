"""T-014: health clearance and re-screening (SAFE-003, SAFE-004).

SAFE-003: a hold opens only with a doctor's clearance and its date, valid for
12 months; nutrition status must not change.
SAFE-004: screening repeats every 12 months, after a gap of more than 90 days,
or when the user reports a new symptom.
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

SECRET = b"clearance-test-secret-0123456789"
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


def _all_no(**over):
    answers = {q: "tidak" for q in QUESTIONS}
    answers.update(over)
    return answers


def _setup(dsn):
    user_id = uuid.uuid4()
    client = _client(dsn)
    auth = {"Authorization": f"Bearer {_token(user_id)}"}
    client.post("/v1/age-check", json={"birth_date": "2000-01-01"}, headers=auth)
    for purpose in ("service", "cross_border"):
        client.post("/v1/consents", json={"purpose": purpose, "doc_version": "2026-12-01"},
                    headers=auth)
    return client, auth, user_id


def _held(client, auth):
    return client.post("/v1/screenings", json={"answers": _all_no(q1="ya")}, headers=auth)


# ---------------------------------------------------------------- SAFE-003


def test_clearance_expires_twelve_months_later(fresh_db):
    """SAFE-003: valid 12 months, computed from the clearance date."""
    client, auth, _ = _setup(fresh_db.dsn)
    sid = _held(client, auth).json()["id"]

    r = client.post("/v1/clearances",
                    json={"screening_id": sid, "cleared_on": "2026-12-01"}, headers=auth)
    assert r.status_code == 201, r.text
    assert r.json()["expires_on"] == "2027-12-01"


def test_clearance_leap_day_rolls_to_february_end(fresh_db):
    """2028 is not a leap year on 2029-02-29, so the expiry must be clamped."""
    from app.domain.rescreening import add_years

    assert add_years(dt.date(2028, 2, 29), 1) == dt.date(2029, 2, 28)


def test_nutrition_status_does_not_change_on_clearance(fresh_db):
    """SAFE-003: opening the training hold never restores a nutrition target."""
    client, auth, _ = _setup(fresh_db.dsn)
    held = _held(client, auth).json()
    assert held["nutrition_status"] == "tanpa_target"

    r = client.post("/v1/clearances",
                    json={"screening_id": held["id"], "cleared_on": "2026-12-01"}, headers=auth)
    assert r.json()["nutrition_status"] == "tanpa_target"

    current = client.get("/v1/screenings/current", headers=auth).json()
    assert current["training_status"] == "aktif"
    assert current["nutrition_status"] == "tanpa_target"


def test_expired_clearance_re_holds_training(fresh_db):
    """SAFE-003 (end of validity): past expires_on the hold applies again."""
    client, auth, _ = _setup(fresh_db.dsn)
    sid = _held(client, auth).json()["id"]
    client.post("/v1/clearances",
                json={"screening_id": sid, "cleared_on": "2025-01-01"}, headers=auth)

    current = client.get("/v1/screenings/current", headers=auth).json()
    assert current["training_status"] == "ditahan", "izin kedaluwarsa tidak menahan lagi"


# ---------------------------------------------------------------- SAFE-004


def test_clearance_requires_a_date_not_in_the_future(fresh_db):
    client, auth, _ = _setup(fresh_db.dsn)
    sid = _held(client, auth).json()["id"]
    r = client.post("/v1/clearances",
                    json={"screening_id": sid, "cleared_on": "2027-06-01"}, headers=auth)
    assert r.status_code == 400, r.text
    assert r.json()["error"]["field"] == "cleared_on"


def test_cannot_clear_someone_elses_screening(fresh_db):
    """NFR-008: a clearance must not touch another user's screening."""
    alice, alice_auth, _ = _setup(fresh_db.dsn)
    bob, bob_auth, _ = _setup(fresh_db.dsn)
    sid = _held(alice, alice_auth).json()["id"]

    r = bob.post("/v1/clearances",
                 json={"screening_id": sid, "cleared_on": "2026-12-01"}, headers=bob_auth)
    assert r.status_code == 404, r.text

    still_held = alice.get("/v1/screenings/current", headers=alice_auth).json()
    assert still_held["training_status"] == "ditahan"


@pytest.mark.parametrize("days", [90, 91])
def test_rescreening_needed_after_more_than_90_days(days):
    """SAFE-004: exactly 90 days is still fine; 91 is not."""
    from app.domain.rescreening import needs_rescreening

    screened_on = dt.date(2026, 12, 29) - dt.timedelta(days=days)
    assert needs_rescreening(screened_on, PINNED_TODAY, new_symptom=False) is (days > 90)


def test_rescreening_needed_after_twelve_months():
    """SAFE-004 annual rule, read together with the 90-day rule.

    A screening exactly one year old is 365 days ago, which already exceeds the
    90-day gap, so the annual rule can never be the sole trigger. Documented
    here rather than pretending the two clauses are independent: the 90-day gap
    is the stricter one and therefore governs (same logic as SAFE-002).
    """
    from app.domain.rescreening import needs_rescreening

    # Just inside 12 months but well past 90 days -> the gap rule fires.
    assert needs_rescreening(dt.date(2026, 6, 29), PINNED_TODAY, new_symptom=False) is True
    # A full year -> also true, for the same conservative reason.
    assert needs_rescreening(dt.date(2025, 12, 29), PINNED_TODAY, new_symptom=False) is True
    # Within the 90-day window -> no re-screening needed.
    assert needs_rescreening(dt.date(2026, 10, 1), PINNED_TODAY, new_symptom=False) is False


def test_new_symptom_always_triggers_rescreening():
    from app.domain.rescreening import needs_rescreening

    assert needs_rescreening(PINNED_TODAY, PINNED_TODAY, new_symptom=True) is True
