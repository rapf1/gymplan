"""T-032 backend: symptom & joint pain reporting (API-20, SAFE-011, SAFE-012)."""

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


def _onboard(dsn: str) -> tuple[TestClient, dict[str, str], uuid.UUID]:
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
    assert client.post(
        "/v1/screenings", json={"answers": {q: "tidak" for q in QUESTIONS}}, headers=headers
    ).status_code == 201
    return client, headers, user_id


@pytest.mark.parametrize(
    "symptom_type", ["nyeri_dada", "pingsan", "sesak_berat", "jantung_berdebar"]
)
def test_safe_011_red_flag_stops_session_and_holds_training(fresh_db, symptom_type):
    client, headers, _user_id = _onboard(fresh_db.dsn)

    r = client.post("/v1/symptoms", json={"type": symptom_type}, headers=headers)
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["stop_session"] is True
    assert body["training_status"] == "ditahan"
    assert "112" in body["emergency_numbers"]
    assert "119" in body["emergency_numbers"]

    # Subsequent screening read reflects the hold immediately (and blocks plan creation).
    current = client.get("/v1/screenings/current", headers=headers)
    assert current.status_code == 200
    assert current.json()["training_status"] == "ditahan"
    assert client.post("/v1/plans", json={}, headers=headers).status_code == 403


def test_safe_012_joint_pain_ge_4_stops_exercise_and_marks_active_injury(fresh_db):
    client, headers, user_id = _onboard(fresh_db.dsn)

    mild = client.post(
        "/v1/symptoms",
        json={"type": "nyeri_sendi", "area": "bahu", "score": 3},
        headers=headers,
    )
    assert mild.status_code == 200, mild.text
    assert mild.json()["recorded"] is False
    assert mild.json()["stop_exercise"] is False
    assert mild.json()["marked_injury_area"] is None

    severe = client.post(
        "/v1/symptoms",
        json={"type": "nyeri_sendi", "area": "bahu", "score": 4},
        headers=headers,
    )
    assert severe.status_code == 201, severe.text
    assert severe.json()["stop_exercise"] is True
    assert severe.json()["marked_injury_area"] == "bahu"

    with psycopg.connect(fresh_db.dsn, autocommit=True) as conn:
        row = conn.execute(
            "select status from injuries where user_id = %s and area = 'bahu'",
            (user_id,),
        ).fetchone()
    assert row is not None and row[0] == "nyeri"


def test_symptom_validation_and_non_downgrade_of_nonaktif_status(fresh_db):
    client, headers, _user_id = _onboard(fresh_db.dsn)

    # Joint pain without area or score is rejected
    bad_area = client.post(
        "/v1/symptoms", json={"type": "nyeri_sendi", "score": 5}, headers=headers
    )
    assert bad_area.status_code == 400
    assert bad_area.json()["error"]["code"] == "INVALID_FIELD"

    bad_score = client.post(
        "/v1/symptoms", json={"type": "nyeri_sendi", "area": "lutut", "score": 11}, headers=headers
    )
    assert bad_score.status_code == 400

    # Pregnancy ('nonaktif') must NEVER be downgraded to 'ditahan' by SAFE-011
    client.post(
        "/v1/screenings",
        json={"answers": {**{q: "tidak" for q in QUESTIONS}, "q5": "ya"}},
        headers=headers,
    )
    r = client.post("/v1/symptoms", json={"type": "nyeri_dada"}, headers=headers)
    assert r.status_code == 201
    assert r.json()["training_status"] == "nonaktif"
    assert r.json()["stop_session"] is True
