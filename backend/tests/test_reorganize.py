"""T-034: plan reorganization after gap or schedule change (API-15, FR-010, FR-115, TC-010)."""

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


def _setup_active_plan(
    dsn: str,
    *,
    last_session_days_ago: int,
    load_kg: float = 40.0,
    equipment: str = "barbell",
) -> tuple[TestClient, dict[str, str], uuid.UUID]:
    user_id = uuid.uuid4()
    reviewer_id = uuid.uuid4()
    ex_id = f"bench_{equipment}"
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
            ") values (%s, 'Bench Press', 'Dorong perlahan.', 'h_push', 'dada', '{}', "
            "%s, 'pemula', '{}', 'test', %s, '2026-12-01T00:00:00Z') "
            "on conflict (id) do nothing",
            (ex_id, equipment, reviewer_id),
        )

    client = _client(dsn)
    headers = _auth(user_id)
    assert client.post(
        "/v1/age-check", json={"birth_date": "1998-06-01"}, headers=headers
    ).status_code == 200
    for purpose in ("service", "cross_border"):
        assert client.post(
            "/v1/consents", json={"purpose": purpose, "doc_version": "2026-12-01"}, headers=headers
        ).status_code == 201
    assert client.post(
        "/v1/screenings", json={"answers": {q: "tidak" for q in QUESTIONS}}, headers=headers
    ).status_code == 201
    assert client.put(
        "/v1/profile",
        json={
            "sex_bmr": "pria",
            "height_cm": 170,
            "weight_kg": 70.0,
            "work_activity": "duduk",
            "recently_active": True,
            "experience_months": 0,
            "goal": "naik_otot",
            "training_days": [1, 3, 5],
            "session_minutes": 60,
            "equipment": [equipment],
            "injuries": [],
            "allergies": [],
            "diet_pattern": "bebas",
            "food_budget_idr": 30000,
        },
        headers=headers,
    ).status_code == 200

    plan_id = uuid.uuid4()
    session_id = uuid.uuid4()
    last_day = PINNED_TODAY - dt.timedelta(days=last_session_days_ago)
    with psycopg.connect(dsn, autocommit=True) as conn:
        conn.execute(
            "insert into plans (id, user_id, rule_version, status) "
            "values (%s, %s, '1.0.0', 'aktif')",
            (plan_id, user_id),
        )
        conn.execute(
            "insert into plan_sessions (id, plan_id, queue_order, template) "
            "values (%s, %s, 0, 'full_a')",
            (session_id, plan_id),
        )
        conn.execute(
            "insert into plan_items (id, plan_session_id, position, exercise_id, "
            "sets, rep_low, rep_high, rir_min, rest_seconds, load_kg) "
            "values (%s, %s, 0, %s, 3, 8, 12, 2, 90, %s)",
            (uuid.uuid4(), session_id, ex_id, load_kg),
        )
        conn.execute(
            "insert into workout_sessions (id, user_id, plan_session_id, client_id, performed_at) "
            "values (%s, %s, %s, %s, %s)",
            (
                uuid.uuid4(),
                user_id,
                session_id,
                uuid.uuid4(),
                dt.datetime.combine(last_day, dt.time(17, 0), tzinfo=dt.timezone.utc),
            ),
        )
    return client, headers, user_id


def test_tc_010_gap_20_days_reduces_40kg_barbell_load_to_35kg(fresh_db):
    """TC-010: last session 20 days ago, 40 kg barbell (step 2.5) -> proposed 35 kg."""
    client, headers, _user_id = _setup_active_plan(
        fresh_db.dsn, last_session_days_ago=20, load_kg=40.0, equipment="barbell"
    )

    r = client.post("/v1/plans/reorganize", json={}, headers=headers)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["gap_days"] == 20
    assert body["volume_reset"] is False
    assert body["sessions"][0]["items"][0]["load_kg"] == 35.0


def test_gap_28_days_uses_80_pct_and_resets_volume_and_updates_days(fresh_db):
    client, headers, user_id = _setup_active_plan(
        fresh_db.dsn, last_session_days_ago=28, load_kg=40.0, equipment="barbell"
    )

    r = client.post("/v1/plans/reorganize", json={"training_days": [0, 2, 4]}, headers=headers)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["gap_days"] == 28
    assert body["volume_reset"] is True
    assert body["sessions"][0]["items"][0]["load_kg"] == 30.0
    # Volume resets to base sets (beginner naik_otot = 2 sets)
    assert body["sessions"][0]["items"][0]["sets"] == 2
    assert body["training_days"] == [0, 2, 4]

    with psycopg.connect(fresh_db.dsn, autocommit=True) as conn:
        days = conn.execute(
            "select training_days from profiles where user_id = %s", (user_id,)
        ).fetchone()[0]
    assert list(days) == [0, 2, 4]
    # Old plan archived, not deleted (FR-116).
    with psycopg.connect(fresh_db.dsn, autocommit=True) as conn:
        statuses = dict(
            conn.execute(
                "select status, count(*) from plans where user_id = %s group by status",
                (user_id,),
            ).fetchall()
        )
    assert statuses == {"arsip": 1, "aktif": 1}


def test_reorganize_day_count_change_fails_cleanly_if_catalog_incomplete(fresh_db):
    client, headers, _user_id = _setup_active_plan(
        fresh_db.dsn, last_session_days_ago=28, load_kg=40.0, equipment="barbell"
    )
    r = client.post("/v1/plans/reorganize", json={"training_days": [0, 3]}, headers=headers)
    assert r.status_code == 422, r.text
    assert r.json()["error"]["code"] == "NO_FEASIBLE_PLAN"


def test_reorganize_validates_training_days_and_blocks_held_screening(fresh_db):
    client, headers, _user_id = _setup_active_plan(
        fresh_db.dsn, last_session_days_ago=5, load_kg=40.0, equipment="barbell"
    )
    bad = client.post("/v1/plans/reorganize", json={"training_days": [1]}, headers=headers)
    assert bad.status_code == 400
    assert bad.json()["error"]["code"] == "INVALID_FIELD"

    # Holding training via SAFE-011 blocks reorganization too.
    client.post("/v1/symptoms", json={"type": "nyeri_dada"}, headers=headers)
    blocked = client.post("/v1/plans/reorganize", json={}, headers=headers)
    assert blocked.status_code == 403
    assert blocked.json()["error"]["code"] == "STATUS_BLOCKED"
