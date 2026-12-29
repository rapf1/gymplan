"""T-033 backend: offline set logging & idempotent sync (API-11, FR-006, FR-117, TC-006).

Contract note (resolves AGENT_MASTER_PROMPT API-11 ambiguity):
``accepted`` and ``duplicates`` count **sets** (``workout_logs`` rows), so a
single-session/single-set retry matches PRD's ``{"accepted": 1, "duplicates": 0}``
example while partial multi-set retries remain unambiguous.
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


def _onboard_with_exercise(dsn: str) -> tuple[TestClient, dict[str, str], uuid.UUID, str]:
    user_id = uuid.uuid4()
    reviewer_id = uuid.uuid4()
    ex_id = "goblet_squat"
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
            ") values (%s, 'Goblet Squat', 'Jongkok perlahan.', 'squat', 'quadriceps', '{}', "
            "'dumbbell', 'pemula', '{}', 'test', %s, '2026-12-01T00:00:00Z') "
            "on conflict (id) do nothing",
            (ex_id, reviewer_id),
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
    return client, headers, user_id, ex_id


def test_tc_006_sync_is_idempotent_by_client_id(fresh_db):
    client, headers, _user_id, ex_id = _onboard_with_exercise(fresh_db.dsn)
    session_cid = str(uuid.uuid4())
    set_cid = str(uuid.uuid4())
    payload = {
        "sessions": [
            {
                "client_id": session_cid,
                "plan_session_id": None,
                "performed_at": "2026-12-29T17:30:00+07:00",
                "sets": [
                    {
                        "client_id": set_cid,
                        "exercise_id": ex_id,
                        "set_no": 1,
                        "load_kg": 20.0,
                        "reps": 12,
                        "rir": 2,
                    }
                ],
            }
        ]
    }

    first = client.post("/v1/logs/sync", json=payload, headers=headers)
    assert first.status_code == 200, first.text
    assert first.json() == {"accepted": 1, "duplicates": 0, "errors": []}

    second = client.post("/v1/logs/sync", json=payload, headers=headers)
    assert second.status_code == 200, second.text
    assert second.json() == {"accepted": 0, "duplicates": 1, "errors": []}

    with psycopg.connect(fresh_db.dsn, autocommit=True) as conn:
        assert conn.execute("select count(*) from workout_sessions").fetchone()[0] == 1
        assert conn.execute("select count(*) from workout_logs").fetchone()[0] == 1


def test_bodyweight_load_zero_is_accepted_and_progress_handles_zero(fresh_db):
    """FR-117 & FR-108: load_kg=0 must sync cleanly and never raise ZeroDivisionError."""
    from app.engine.training import progress

    client, headers, _user_id, ex_id = _onboard_with_exercise(fresh_db.dsn)
    payload = {
        "sessions": [
            {
                "client_id": str(uuid.uuid4()),
                "plan_session_id": None,
                "performed_at": "2026-12-29T18:00:00+07:00",
                "sets": [
                    {
                        "client_id": str(uuid.uuid4()),
                        "exercise_id": ex_id,
                        "set_no": 1,
                        "load_kg": 0.0,
                        "reps": 12,
                        "rir": 2,
                    }
                ],
            }
        ]
    }
    r = client.post("/v1/logs/sync", json=payload, headers=headers)
    assert r.status_code == 200, r.text
    assert r.json() == {"accepted": 1, "duplicates": 0, "errors": []}

    # FR-108: bodyweight progresses reps up to high + 5 without dividing by zero.
    load, high = progress(0, 0, [12, 12, 12], [2, 2, 2], high=12, rir_min=2, current_high=12)
    assert (load, high) == (0, 17)


def test_sync_rejects_out_of_range_and_reused_client_id_with_different_payload(fresh_db):
    client, headers, _user_id, ex_id = _onboard_with_exercise(fresh_db.dsn)

    # FR-117 boundaries: load 0-500, reps 1-100, rir 0-10
    bad = {
        "sessions": [
            {
                "client_id": str(uuid.uuid4()),
                "performed_at": "2026-12-29T18:00:00+07:00",
                "sets": [
                    {
                        "client_id": str(uuid.uuid4()),
                        "exercise_id": ex_id,
                        "set_no": 1,
                        "load_kg": 501.0,
                        "reps": 10,
                        "rir": 2,
                    }
                ],
            }
        ]
    }
    assert client.post("/v1/logs/sync", json=bad, headers=headers).status_code == 400

    # Naive timestamps without timezone must be rejected so timestamptz never drifts.
    naive = {
        "sessions": [
            {
                "client_id": str(uuid.uuid4()),
                "performed_at": "2026-12-29T18:00:00",
                "sets": [],
            }
        ]
    }
    assert client.post("/v1/logs/sync", json=naive, headers=headers).status_code == 400

    # Reusing a set client_id with a different payload must report an error, never overwrite.
    session_cid = str(uuid.uuid4())
    set_cid = str(uuid.uuid4())
    base_set = {
        "client_id": set_cid,
        "exercise_id": ex_id,
        "set_no": 1,
        "load_kg": 20.0,
        "reps": 10,
        "rir": 2,
    }
    assert client.post(
        "/v1/logs/sync",
        json={
            "sessions": [{
                "client_id": session_cid,
                "performed_at": "2026-12-29T18:00:00+07:00",
                "sets": [base_set],
            }]
        },
        headers=headers,
    ).json()["accepted"] == 1

    tampered = dict(base_set, load_kg=50.0)
    res = client.post(
        "/v1/logs/sync",
        json={
            "sessions": [{
                "client_id": session_cid,
                "performed_at": "2026-12-29T18:00:00+07:00",
                "sets": [tampered],
            }]
        },
        headers=headers,
    )
    assert res.status_code == 200
    body = res.json()
    assert body["accepted"] == 0
    assert len(body["errors"]) == 1
    assert body["errors"][0]["code"] == "IDEMPOTENCY_KEY_REUSED"

    with psycopg.connect(fresh_db.dsn, autocommit=True) as conn:
        stored_load = conn.execute("select load_kg from workout_logs").fetchone()[0]
    assert float(stored_load) == 20.0
