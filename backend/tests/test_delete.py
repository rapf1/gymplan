"""T-051: account deletion and tombstone replay (FR-013, PDP-005..007, TC-013)."""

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


def _seed_user_data(dsn: str, client: TestClient, headers: dict[str, str]) -> None:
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
            "sex_bmr": "pria", "height_cm": 170, "weight_kg": 70.0,
            "work_activity": "duduk", "recently_active": True, "experience_months": 0,
            "goal": "naik_otot", "training_days": [1, 3, 5], "session_minutes": 60,
            "equipment": ["dumbbell"], "injuries": [{"area": "bahu", "status": "riwayat"}],
            "allergies": [], "diet_pattern": "bebas", "food_budget_idr": 30000,
        },
        headers=headers,
    ).status_code == 200
    assert client.post(
        "/v1/body-metrics",
        json={"measured_on": "2026-12-29", "weight_kg": 70.0, "confirmed": False},
        headers=headers,
    ).status_code == 201


def test_tc_013_delete_account_empties_user_tables_and_rejects_future_auth(fresh_db):
    user_id = uuid.uuid4()
    other_id = uuid.uuid4()
    client = _client(fresh_db.dsn)
    headers = _auth(user_id)
    other_headers = _auth(other_id)
    _seed_user_data(fresh_db.dsn, client, headers)
    _seed_user_data(fresh_db.dsn, client, other_headers)

    # Requires explicit confirmation
    refused = client.request("DELETE", "/v1/account", json={"confirm": False}, headers=headers)
    assert refused.status_code == 400
    assert refused.json()["error"]["code"] == "INVALID_FIELD"

    deleted = client.request("DELETE", "/v1/account", json={"confirm": True}, headers=headers)
    assert deleted.status_code == 202, deleted.text
    assert deleted.json()["status"] == "deleted"

    # Subsequent API access with the old unexpired JWT must fail with 401.
    after = client.get("/v1/me", headers=headers)
    assert after.status_code == 401, after.text
    assert after.json()["error"]["code"] == "UNAUTHENTICATED"

    # All direct user tables empty for deleted user; other user untouched.
    with psycopg.connect(fresh_db.dsn, autocommit=True) as conn:
        for table in ("consents", "screenings", "profiles", "injuries", "body_metrics"):
            left = conn.execute(
                f"select count(*) from {table} where user_id = %s", (user_id,)
            ).fetchone()[0]
            assert left == 0, f"{table} still has rows for deleted user"
            kept = conn.execute(
                f"select count(*) from {table} where user_id = %s", (other_id,)
            ).fetchone()[0]
            assert kept >= 1, f"{table} lost rows for unrelated user"
        assert conn.execute(
            "select count(*) from users where id = %s", (user_id,)
        ).fetchone()[0] == 0
        # Tombstone recorded with no health data (PDP-007).
        assert conn.execute(
            "select count(*) from deleted_account_tombstones where user_id = %s", (user_id,)
        ).fetchone()[0] == 1


def test_pdp_007_replay_deletions_reapplies_tombstones_after_backup_restore(fresh_db):
    from app.domain.privacy import replay_deletions

    user_id = uuid.uuid4()
    surviving_id = uuid.uuid4()
    with psycopg.connect(fresh_db.dsn, autocommit=True) as conn:
        conn.execute(
            "insert into users (id, birth_date) values (%s, '1999-01-01'), (%s, '1998-01-01')",
            (user_id, surviving_id),
        )
        conn.execute(
            "insert into deleted_account_tombstones (user_id) values (%s)", (user_id,)
        )
        removed = replay_deletions(conn)
        assert removed == 1
        assert conn.execute(
            "select count(*) from users where id = %s", (user_id,)
        ).fetchone()[0] == 0
        assert conn.execute(
            "select count(*) from users where id = %s", (surviving_id,)
        ).fetchone()[0] == 1


def test_tombstone_table_and_definer_functions_prevent_cross_user_abuse(fresh_db):
    user_a = uuid.uuid4()
    user_b = uuid.uuid4()
    with psycopg.connect(fresh_db.dsn, autocommit=True) as conn:
        conn.execute(
            "insert into users (id, birth_date) values (%s, '1999-01-01'), (%s, '1999-01-01')",
            (user_a, user_b),
        )
    with psycopg.connect(fresh_db.dsn, autocommit=False) as conn:
        conn.execute("set local role app_user")
        conn.execute("select set_config('app.user_id', %s, true)", (str(user_a),))
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            conn.execute("select * from deleted_account_tombstones").fetchall()
        conn.rollback()
    with psycopg.connect(fresh_db.dsn, autocommit=False) as conn:
        conn.execute("set local role app_user")
        conn.execute("select set_config('app.user_id', %s, true)", (str(user_a),))
        with pytest.raises(psycopg.errors.RaiseException):
            conn.execute("select record_account_deletion(%s)", (user_b,))
        conn.rollback()
