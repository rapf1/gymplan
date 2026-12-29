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


def test_expired_clearance_blocks_plan_creation(fresh_db):
    """SAFE-003 end of validity, proven at the real gate: /v1/plans answers 403.

    The clearance was valid when granted but has since expired, so the hold
    applies again and plan creation must be refused through the API -- not just
    reported as 'ditahan' by a status endpoint.
    """
    from app.api.screenings import _effective_training_status, _latest  # noqa: F401
    from app.db.session import user_transaction

    client, auth, user_id = _setup(fresh_db.dsn)
    sid = _held(client, auth).json()["id"]

    # Granted with a date far enough back that the 12-month validity is over.
    r = client.post("/v1/clearances",
                    json={"screening_id": sid, "cleared_on": "2024-01-01"}, headers=auth)
    assert r.status_code == 201, r.text

    # The raw row still says 'aktif' (the clearance wrote it), yet the effective
    # status must be 'ditahan' and the plan gate must refuse.
    with user_transaction(fresh_db.dsn, user_id) as conn:
        row = _latest(conn, user_id)
    assert row[2] == "aktif", "prasyarat test: baris mentah masih aktif"
    assert _effective_training_status(row) == "ditahan", "izin kedaluwarsa"

    plan = client.post("/v1/plans", json={}, headers=auth)
    assert plan.status_code == 403, plan.text
    assert plan.json()["error"]["code"] == "STATUS_BLOCKED"


def test_valid_clearance_allows_plan_creation(fresh_db):
    """The same gate opens while the clearance is still valid."""
    client, auth, _user = _setup(fresh_db.dsn)
    client.put("/v1/profile", json={
        "sex_bmr": "pria", "height_cm": 170, "weight_kg": 60.0,
        "work_activity": "duduk", "recently_active": True, "experience_months": 0,
        "goal": "naik_otot", "training_days": [1, 3, 5], "session_minutes": 60,
        "equipment": ["dumbbell"], "injuries": [], "allergies": [],
        "diet_pattern": "bebas", "food_budget_idr": 30000,
    }, headers=auth)
    sid = _held(client, auth).json()["id"]
    r = client.post("/v1/clearances",
                    json={"screening_id": sid, "cleared_on": "2026-12-01"}, headers=auth)
    assert r.status_code == 201, r.text

    plan = client.post("/v1/plans", json={}, headers=auth)
    assert plan.status_code == 201, plan.text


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


@pytest.mark.parametrize(
    ("screening_age_days", "training_gap_days", "expected", "why"),
    [
        (30, 120, True, "jeda latihan panjang meski baru diskrining"),
        (120, 1, False, "diskrining lama tapi masih latihan, belum setahun"),
        (30, 2, False, "baru diskrining, masih latihan"),
    ],
)
def test_safe_004_gap_is_training_gap_not_screening_age(
    screening_age_days, training_gap_days, expected, why
):
    """SAFE-004: the >90 day trigger is a *training* gap, not the screening's age.

    Two different clocks. Each case below separates them: the first would pass
    under either clock, the second fails under a screening-age rule (120 > 90)
    but must not fire because the user trains, and the third fails under neither.
    A test that only varied the training gap would not prove which clock the
    implementation reads.
    """
    from app.domain.rescreening import needs_rescreening

    today = dt.date(2026, 12, 29)
    screened = today - dt.timedelta(days=screening_age_days)

    assert needs_rescreening(
        last_screened_on=screened,
        today=today,
        new_symptom=False,
        days_since_last_training=training_gap_days,
    ) is expected, why


def test_safe_004_training_gap_boundary_is_90_days():
    from app.domain.rescreening import needs_rescreening

    today = dt.date(2026, 12, 29)
    screened = today - dt.timedelta(days=10)

    assert needs_rescreening(last_screened_on=screened, today=today, new_symptom=False,
                             days_since_last_training=90) is False
    assert needs_rescreening(last_screened_on=screened, today=today, new_symptom=False,
                             days_since_last_training=91) is True


def test_safe_004_annual_rule_still_uses_screening_age():
    """The 12-month clause really is about the screening's age."""
    from app.domain.rescreening import needs_rescreening

    today = dt.date(2026, 12, 29)
    assert needs_rescreening(last_screened_on=dt.date(2025, 12, 28), today=today,
                             new_symptom=False, days_since_last_training=1) is True
    assert needs_rescreening(last_screened_on=dt.date(2025, 12, 29), today=today,
                             new_symptom=False, days_since_last_training=1) is False




def test_new_symptom_always_triggers_rescreening():
    from app.domain.rescreening import needs_rescreening

    assert needs_rescreening(PINNED_TODAY, PINNED_TODAY, new_symptom=True) is True
