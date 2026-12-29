"""Regression tests for post-audit fixes (API-16, PRD B/F7, research arm, correction_kcal)."""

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


def _client(dsn: str, *, enable_diagnostics: bool = True) -> TestClient:
    return TestClient(
        create_app(
            settings=Settings(
                auth_keys={KID: SECRET},
                auth_algorithms=["HS256"],
                database_url=dsn,
                enable_diagnostics=enable_diagnostics,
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


def _onboard(
    dsn: str,
    *,
    q7: str = "tidak",
    research: bool = False,
    birth_date: str = "1999-06-29",
) -> tuple[TestClient, dict[str, str], uuid.UUID]:
    client = _client(dsn)
    user_id = uuid.uuid4()
    headers = _auth(user_id)
    assert client.post(
        "/v1/age-check", json={"birth_date": birth_date}, headers=headers
    ).status_code == 200
    purposes = ["service", "cross_border"] + (["research"] if research else [])
    for p in purposes:
        assert client.post(
            "/v1/consents", json={"purpose": p, "doc_version": "2026-12-01"}, headers=headers
        ).status_code == 201
    answers = {q: "tidak" for q in QUESTIONS}
    answers["q7"] = q7
    assert client.post(
        "/v1/screenings", json={"answers": answers}, headers=headers
    ).status_code == 201
    return client, headers, user_id


def test_api_16_adherence_persists_and_blocks_hidden_status(fresh_db):
    client, headers, user_id = _onboard(fresh_db.dsn)

    r = client.post(
        "/v1/adherence",
        json={"day": "2026-12-29", "followed_target": True},
        headers=headers,
    )
    assert r.status_code == 200, r.text
    assert r.json() == {"day": "2026-12-29", "followed_target": True}

    # Upsert same day flips cleanly to False.
    r2 = client.post(
        "/v1/adherence",
        json={"day": "2026-12-29", "followed_target": False},
        headers=headers,
    )
    assert r2.status_code == 200
    assert r2.json()["followed_target"] is False

    # Future date rejected.
    bad = client.post(
        "/v1/adherence",
        json={"day": "2026-12-30", "followed_target": True},
        headers=headers,
    )
    assert bad.status_code == 400
    assert bad.json()["error"]["code"] == "INVALID_FIELD"

    # Hidden nutrition status (SAFE-014) rejects API-16.
    c_hid, h_hid, _ = _onboard(fresh_db.dsn, q7="ya")
    blocked = c_hid.post(
        "/v1/adherence",
        json={"day": "2026-12-29", "followed_target": True},
        headers=h_hid,
    )
    assert blocked.status_code == 403
    assert blocked.json()["error"]["code"] == "STATUS_BLOCKED"

    with psycopg.connect(fresh_db.dsn, autocommit=True) as conn:
        count = conn.execute(
            "select count(*) from adherence_reports where user_id = %s", (user_id,)
        ).fetchone()[0]
    assert count == 1


def test_corrections_endpoint_honours_static_research_arm_and_keeps_safe_008(fresh_db):
    client, headers, user_id = _onboard(fresh_db.dsn, research=True)
    assert client.put(
        "/v1/profile",
        json={
            "sex_bmr": "wanita", "height_cm": 160, "weight_kg": 70.0,
            "work_activity": "duduk", "recently_active": True, "experience_months": 0,
            "goal": "turun_lemak", "training_days": [1, 3, 5, 6], "session_minutes": 60,
            "equipment": ["dumbbell"], "injuries": [],
            "allergies": [], "diet_pattern": "bebas", "food_budget_idr": 30000,
        },
        headers=headers,
    ).status_code == 200

    # Force active 'statis' research enrollment.
    with psycopg.connect(fresh_db.dsn, autocommit=True) as conn:
        conn.execute(
            "insert into research_enrollments (user_id, study_code, arm, stratum, enrolled_at) "
            "values (%s, 'GP-STATIC-TEST', 'statis', 'wanita:pemula', now())",
            (user_id,),
        )

    # Routine FR-207 correction (-100) must be suppressed to 0 in statis arm.
    routine = client.post(
        "/v1/corrections/evaluate",
        json={
            "week1": {"weighins": [70.0, 70.0, 70.0]},
            "week2": {"weighins": [69.93, 69.93, 69.93]},
            "days_followed": 14,
            "cumulative": 0,
            "current_kcal": 1790,
        },
        headers=headers,
    )
    assert routine.status_code == 200, routine.text
    assert routine.json()["correction_kcal"] == 0
    assert routine.json()["reason"] == "statis"

    # SAFE-008 (+200 fast loss) MUST stay active even in statis arm.
    fast_loss = client.post(
        "/v1/corrections/evaluate",
        json={
            "week1": {"weighins": [70.0, 70.0, 70.0]},
            "week2": {"weighins": [69.0, 69.0, 69.0]},
            "days_followed": 4,
            "cumulative": -300,
            "current_kcal": 1790,
        },
        headers=headers,
    )
    assert fast_loss.status_code == 200, fast_loss.text
    assert fast_loss.json()["correction_kcal"] == 200
    assert fast_loss.json()["reason"] == "safe_008"


def test_nutrition_target_reads_latest_stored_correction_kcal(fresh_db):
    client, headers, user_id = _onboard(fresh_db.dsn)
    assert client.put(
        "/v1/profile",
        json={
            "sex_bmr": "wanita", "height_cm": 160, "weight_kg": 70.0,
            "work_activity": "duduk", "recently_active": True, "experience_months": 0,
            "goal": "turun_lemak", "training_days": [1, 3, 5, 6], "session_minutes": 60,
            "equipment": ["dumbbell"], "injuries": [],
            "allergies": [], "diet_pattern": "bebas", "food_budget_idr": 30000,
        },
        headers=headers,
    ).status_code == 200

    base = client.get("/v1/nutrition/target", headers=headers).json()["target"]["kcal"]
    assert base == 1790

    with psycopg.connect(fresh_db.dsn, autocommit=True) as conn:
        conn.execute(
            "insert into nutrition_targets ("
            "id, user_id, rule_version, inputs, kcal, protein_g, fat_g, carb_g, "
            "fiber_g, water_ml, correction_kcal, valid_from"
            ") values (%s, %s, '1.0.0', '{}', 1690, 112, 47, 205, 32, 2350, -100, '2026-12-29')",
            (uuid.uuid4(), user_id),
        )

    adjusted = client.get("/v1/nutrition/target", headers=headers).json()
    assert adjusted["target"]["kcal"] == 1690
    assert adjusted["correction_kcal"] == -100


def test_hidden_status_profile_omits_height_and_weight_prd_b(fresh_db):
    client, headers, user_id = _onboard(fresh_db.dsn, q7="ya")
    r = client.put(
        "/v1/profile",
        json={
            "sex_bmr": "wanita",
            "work_activity": "duduk",
            "recently_active": True,
            "experience_months": 0,
            "goal": "kekuatan",
            "training_days": [1, 3, 5],
            "session_minutes": 60,
            "equipment": ["dumbbell"],
            "injuries": [],
            "allergies": [],
            "diet_pattern": "bebas",
        },
        headers=headers,
    )
    assert r.status_code == 200, r.text
    assert r.json()["height_cm"] is None
    assert r.json()["weight_kg"] is None

    # Normal target user omitting height_cm/weight_kg must be rejected with 400.
    c2, h2, _ = _onboard(fresh_db.dsn, q7="tidak")
    bad = c2.put(
        "/v1/profile",
        json={
            "sex_bmr": "wanita",
            "work_activity": "duduk",
            "recently_active": True,
            "experience_months": 0,
            "goal": "kekuatan",
            "training_days": [1, 3, 5],
            "session_minutes": 60,
            "equipment": ["dumbbell"],
            "injuries": [],
            "allergies": [],
            "diet_pattern": "bebas",
        },
        headers=h2,
    )
    assert bad.status_code == 400
    assert bad.json()["error"]["code"] == "INVALID_FIELD"


def test_prd_f7_user_aging_past_60_is_blocked_but_can_export(fresh_db):
    client, headers, user_id = _onboard(fresh_db.dsn, birth_date="1966-12-29")
    # Still 60 today -> allowed.
    assert client.get("/v1/screenings/current", headers=headers).status_code == 200

    # Simulate turning 61 later.
    with psycopg.connect(fresh_db.dsn, autocommit=True) as conn:
        conn.execute(
            "update users set birth_date = '1965-12-28' where id = %s", (user_id,)
        )

    blocked = client.get("/v1/screenings/current", headers=headers)
    assert blocked.status_code == 403, blocked.text
    assert blocked.json()["error"]["code"] == "STATUS_BLOCKED"

    # Data export must remain accessible (PRD F7).
    assert client.get("/v1/export", headers=headers).status_code == 200


def test_diagnostic_routes_disabled_in_production_mode(fresh_db):
    client = _client(fresh_db.dsn, enable_diagnostics=False)
    headers = _auth(uuid.uuid4())
    for method, path in [
        ("POST", "/v1/_echo"),
        ("GET", "/v1/_boom"),
        ("POST", "/v1/_whoami"),
        ("POST", "/v1/_screening_probe"),
    ]:
        r = client.request(method, path, headers=headers)
        assert r.status_code == 404, f"{method} {path} should not exist in prod"
