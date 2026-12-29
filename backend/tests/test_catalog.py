"""T-030: reviewed exercise catalog (FR-004, API-08, TC-004).

Only rows with ``reviewed_at IS NOT NULL`` may be returned, filtered safely with
parameterized SQL and paginated deterministically in alphabetical order.
"""

from __future__ import annotations

import secrets
import time
import uuid

import jwt
import psycopg
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app

SECRET = secrets.token_bytes(32)
KID = "test"
NOW = int(time.time())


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


def _seed_exercises(dsn: str, reviewer_id: uuid.UUID) -> None:
    with psycopg.connect(dsn, autocommit=True) as conn:
        conn.execute(
            "insert into users (id, birth_date, role) values (%s, '1990-01-01', 'reviewer') "
            "on conflict (id) do nothing",
            (reviewer_id,),
        )
        rows = [
            (
                "goblet_squat",
                "Goblet Squat",
                "Pegang dumbbell di depan dada lalu jongkok perlahan.",
                "squat",
                "quadriceps",
                ["glute"],
                "dumbbell",
                "pemula",
                ["lutut"],
                None,
                None,
                "internal-test",
                reviewer_id,
                "2026-12-01T00:00:00Z",
            ),
            (
                "unreviewed_press",
                "Press Belum Diperiksa",
                "Draf instruksi belum ditinjau.",
                "h_push",
                "dada",
                ["bahu", "triceps"],
                "dumbbell",
                "pemula",
                ["bahu"],
                None,
                None,
                "draft-test",
                None,
                None,
            ),
        ]
        for row in rows:
            conn.execute(
                "insert into exercises ("
                "id, name_id, instructions_id, pattern, primary_muscle, secondary_muscles, "
                "equipment, level, excluded_areas, media_url, media_license, source, "
                "reviewed_by, reviewed_at"
                ") values (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                row,
            )


def test_tc_004_unreviewed_exercise_is_hidden_from_api_08(fresh_db):
    """TC-004: an exercise without reviewed_at must never appear in GET /v1/exercises."""
    reviewer_id = uuid.uuid4()
    _seed_exercises(fresh_db.dsn, reviewer_id)
    client = _client(fresh_db.dsn)

    r = client.get("/v1/exercises", headers=_auth(uuid.uuid4()))
    assert r.status_code == 200, r.text
    ids = [item["id"] for item in r.json()["items"]]
    assert ids == ["goblet_squat"]


def test_filters_alias_and_pagination(fresh_db):
    reviewer_id = uuid.uuid4()
    _seed_exercises(fresh_db.dsn, reviewer_id)
    with psycopg.connect(fresh_db.dsn, autocommit=True) as conn:
        for row in [
            (
                "barbell_row",
                "Barbell Row",
                "Tarik barbell ke perut bawah.",
                "h_pull",
                "punggung",
                ["biceps"],
                "barbell",
                "menengah",
                ["punggung bawah"],
                None,
                None,
                "internal-test",
                reviewer_id,
                "2026-12-01T00:00:00Z",
            ),
            (
                "db_bench",
                "Dumbbell Bench Press",
                "Dorong dumbbell lurus ke atas.",
                "h_push",
                "dada",
                ["bahu", "triceps"],
                "dumbbell",
                "pemula",
                ["bahu"],
                "https://raw.githubusercontent.com/yuhonas/free-exercise-db/main/x.jpg",
                "unknown",
                "internal-test",
                reviewer_id,
                "2026-12-01T00:00:00Z",
            ),
        ]:
            conn.execute(
                "insert into exercises ("
                "id, name_id, instructions_id, pattern, primary_muscle, secondary_muscles, "
                "equipment, level, excluded_areas, media_url, media_license, source, "
                "reviewed_by, reviewed_at"
                ") values (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                row,
            )

    client = _client(fresh_db.dsn)
    headers = _auth(uuid.uuid4())

    # Alphabetical order + pagination
    p1 = client.get("/v1/exercises?limit=2&offset=0", headers=headers)
    assert p1.status_code == 200
    assert [i["id"] for i in p1.json()["items"]] == ["barbell_row", "db_bench"]
    assert p1.json()["pagination"] == {"limit": 2, "offset": 0, "total": 3}

    # D-01: banned free-exercise-db media URL is stripped even if row carries it
    db_bench = p1.json()["items"][1]
    assert db_bench["media_url"] is None
    assert db_bench["media_license"] is None

    # Legacy engine alias 'quads' maps to PRD D1 'quadriceps'
    quads = client.get("/v1/exercises?muscle=quads", headers=headers)
    assert [i["id"] for i in quads.json()["items"]] == ["goblet_squat"]

    # Combined filters
    combo = client.get("/v1/exercises?equipment=dumbbell&level=pemula", headers=headers)
    assert [i["id"] for i in combo.json()["items"]] == ["db_bench", "goblet_squat"]

    # Invalid level -> 400 INVALID_FIELD
    bad = client.get("/v1/exercises?level=dewa", headers=headers)
    assert bad.status_code == 400
    assert bad.json()["error"]["code"] == "INVALID_FIELD"
    assert bad.json()["error"]["field"] == "level"

    # Parameterized SQL resists injection payload
    sqli = client.get("/v1/exercises", params={"muscle": "dada' OR 1=1 --"}, headers=headers)
    assert sqli.status_code == 200
    assert sqli.json()["items"] == []

    # Auth required
    unauth = client.get("/v1/exercises")
    assert unauth.status_code == 401


def test_safe_media_url_rejects_protocol_relative_and_unsafe_schemes():
    from app.domain.exercises import safe_media_url

    assert safe_media_url("https://cdn.example.com/squat.png", "CC-BY-4.0") == (
        "https://cdn.example.com/squat.png"
    )
    assert safe_media_url("/assets/squat.png", "original") == "/assets/squat.png"
    assert safe_media_url("//evil.example/squat.png", "CC-BY-4.0") is None
    assert safe_media_url("/\\evil.example/squat.png", "CC-BY-4.0") is None
    assert safe_media_url("http://insecure.example/squat.png", "CC-BY-4.0") is None
    assert safe_media_url("javascript:alert(1)", "CC-BY-4.0") is None

