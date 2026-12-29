"""T-031: substitute selection and injury filtering (FR-005, FR-113, TC-005).

API-09 returns at most 5 reviewed substitutes matching pattern, primary muscle,
equipment, level, and active injury exclusions, ordered alphabetically.
API-10 applies only a substitute that passes those exact same rules.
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


def _seed_press_catalog(dsn: str) -> None:
    reviewer_id = uuid.uuid4()
    rows = [
        ("ex_base", "Dumbbell Press", "h_push", "dada", "dumbbell", "pemula", [], True),
        (
            "ex_bad_shoulder", "Alpha Shoulder Press", "h_push", "dada",
            "dumbbell", "pemula", ["bahu"], True,
        ),
        (
            "ex_unreviewed", "Beta Unreviewed Press", "h_push", "dada",
            "dumbbell", "pemula", [], False,
        ),
        ("ex_wrong_equip", "Gamma Cable Press", "h_push", "dada", "kabel", "pemula", [], True),
        (
            "ex_wrong_level", "Delta Advanced Press", "h_push", "dada",
            "dumbbell", "menengah", [], True,
        ),
        ("ex_wrong_pattern", "Epsilon Fly", "fly", "dada", "dumbbell", "pemula", [], True),
        ("ex_wrong_muscle", "Zeta Back Push", "h_push", "punggung", "dumbbell", "pemula", [], True),
        ("ex_ok_f", "Fajar Press", "h_push", "dada", "dumbbell", "pemula", ["lutut"], True),
        ("ex_ok_c", "Cahya Press", "h_push", "dada", "dumbbell", "pemula", [], True),
        ("ex_ok_e", "Eka Press", "h_push", "dada", "dumbbell", "pemula", [], True),
        ("ex_ok_b", "Budi Press", "h_push", "dada", "dumbbell", "pemula", [], True),
        ("ex_ok_a", "Adi Press", "h_push", "dada", "dumbbell", "pemula", [], True),
        ("ex_ok_d", "Dina Press", "h_push", "dada", "dumbbell", "pemula", [], True),
    ]
    with psycopg.connect(dsn, autocommit=True) as conn:
        conn.execute(
            "insert into users (id, birth_date, role) values (%s, '1990-01-01', 'reviewer') "
            "on conflict (id) do nothing",
            (reviewer_id,),
        )
        for ex_id, name, pattern, muscle, equip, level, excluded, reviewed in rows:
            conn.execute(
                "insert into exercises ("
                "id, name_id, instructions_id, pattern, primary_muscle, secondary_muscles, "
                "equipment, level, excluded_areas, source, reviewed_by, reviewed_at"
                ") values (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                (
                    ex_id,
                    name,
                    f"Instruksi untuk {name}.",
                    pattern,
                    muscle,
                    [],
                    equip,
                    level,
                    excluded,
                    "internal-test",
                    reviewer_id if reviewed else None,
                    "2026-12-01T00:00:00Z" if reviewed else None,
                ),
            )


def _setup_user_with_plan_item(
    dsn: str,
    *,
    injuries: list[dict[str, str]] | None = None,
    equipment: list[str] | None = None,
    experience_months: int = 0,
    current_exercise_id: str = "ex_base",
) -> tuple[TestClient, dict[str, str], uuid.UUID, uuid.UUID]:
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
    profile = {
        "sex_bmr": "pria",
        "height_cm": 170,
        "weight_kg": 70.0,
        "work_activity": "duduk",
        "recently_active": True,
        "experience_months": experience_months,
        "goal": "naik_otot",
        "training_days": [1, 3, 5],
        "session_minutes": 60,
        "equipment": equipment or ["dumbbell"],
        "injuries": injuries or [],
        "allergies": [],
        "diet_pattern": "bebas",
        "food_budget_idr": 30000,
    }
    assert client.put("/v1/profile", json=profile, headers=headers).status_code == 200

    plan_id = uuid.uuid4()
    session_id = uuid.uuid4()
    item_id = uuid.uuid4()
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
            "sets, rep_low, rep_high, rir_min, rest_seconds) "
            "values (%s, %s, 0, %s, 3, 8, 12, 2, 90)",
            (item_id, session_id, current_exercise_id),
        )
    return client, headers, user_id, item_id


def test_tc_005_shoulder_pain_excludes_forbidden_substitutes_and_caps_at_five(fresh_db):
    """TC-005 + FR-005 + FR-113: max 5, alphabetical, strict filters."""
    _seed_press_catalog(fresh_db.dsn)
    client, headers, _user_id, item_id = _setup_user_with_plan_item(
        fresh_db.dsn,
        injuries=[{"area": "bahu", "status": "nyeri"}],
    )

    r = client.get(f"/v1/plan-items/{item_id}/substitutes", headers=headers)
    assert r.status_code == 200, r.text
    items = r.json()["items"]
    assert len(items) == 5
    # Alphabetical order; shoulder-excluded, unreviewed, wrong equip/level/pattern/muscle,
    # and the current exercise are all excluded.
    assert [i["id"] for i in items] == ["ex_ok_a", "ex_ok_b", "ex_ok_c", "ex_ok_d", "ex_ok_e"]


def test_patch_applies_valid_substitute_and_rejects_filtered_ones(fresh_db):
    _seed_press_catalog(fresh_db.dsn)
    client, headers, _user_id, item_id = _setup_user_with_plan_item(
        fresh_db.dsn,
        injuries=[{"area": "bahu", "status": "nyeri"}],
    )

    with psycopg.connect(fresh_db.dsn, autocommit=True) as conn:
        conn.execute("update plan_items set load_kg = 60.0 where id = %s", (item_id,))

    ok = client.patch(
        f"/v1/plan-items/{item_id}", json={"exercise_id": "ex_ok_a"}, headers=headers
    )
    assert ok.status_code == 200, ok.text
    assert ok.json()["exercise_id"] == "ex_ok_a"
    assert ok.json()["load_kg"] is None

    for bad_id, reason in [
        ("ex_bad_shoulder", "cedera:bahu"),
        ("ex_unreviewed", "belum_diperiksa"),
        ("ex_wrong_equip", "alat"),
        ("ex_wrong_level", "level"),
        ("ex_wrong_pattern", "pola"),
        ("ex_wrong_muscle", "otot_utama"),
    ]:
        bad = client.patch(
            f"/v1/plan-items/{item_id}", json={"exercise_id": bad_id}, headers=headers
        )
        assert bad.status_code == 422, f"{bad_id}: {bad.text}"
        assert bad.json()["error"]["code"] == "NO_FEASIBLE_PLAN"
        assert reason in bad.json()["error"]["message"]


def test_history_injury_does_not_block_and_other_user_cannot_access(fresh_db):
    _seed_press_catalog(fresh_db.dsn)
    client, headers, _user_id, item_id = _setup_user_with_plan_item(
        fresh_db.dsn,
        injuries=[{"area": "bahu", "status": "riwayat"}],
    )
    r = client.get(f"/v1/plan-items/{item_id}/substitutes", headers=headers)
    assert r.status_code == 200
    assert "ex_bad_shoulder" in [i["id"] for i in r.json()["items"]]

    # Another onboarded user cannot view or mutate someone else's plan item (RLS)
    other_client, other_headers, _other_id, _other_item = _setup_user_with_plan_item(
        fresh_db.dsn,
        injuries=[],
    )
    assert other_client.get(
        f"/v1/plan-items/{item_id}/substitutes", headers=other_headers
    ).status_code == 404
    assert other_client.patch(
        f"/v1/plan-items/{item_id}",
        json={"exercise_id": "ex_ok_a"},
        headers=other_headers,
    ).status_code == 404


def test_create_plan_applies_injury_and_equipment_filter(fresh_db):
    """POST /v1/plans must not bypass filters when reviewed exercises exist."""
    reviewer_id = uuid.uuid4()
    with psycopg.connect(fresh_db.dsn, autocommit=True) as conn:
        conn.execute(
            "insert into users (id, birth_date, role) values (%s, '1990-01-01', 'reviewer')",
            (reviewer_id,),
        )
        # Only shoulder-excluded press exists in the reviewed catalog.
        conn.execute(
            "insert into exercises ("
            "id, name_id, instructions_id, pattern, primary_muscle, secondary_muscles, "
            "equipment, level, excluded_areas, source, reviewed_by, reviewed_at"
            ") values ('only_shoulder', 'Shoulder Only', 'Inst', 'h_push', 'dada', '{}', "
            "'dumbbell', 'pemula', '{bahu}', 'test', %s, '2026-12-01T00:00:00Z')",
            (reviewer_id,),
        )

    client, headers, _user_id, _item_id = _setup_user_with_plan_item(
        fresh_db.dsn,
        injuries=[{"area": "bahu", "status": "nyeri"}],
        current_exercise_id="only_shoulder",
    )
    r = client.post("/v1/plans", json={}, headers=headers)
    assert r.status_code == 422, r.text
    assert r.json()["error"]["code"] == "NO_FEASIBLE_PLAN"
    assert "h_push" in r.json()["error"]["message"]


def test_injuries_area_check_constraint_enforced_in_db(fresh_db):
    """Migration 0004 enforces the 8 PRD B injury areas at the database layer."""
    user_id = uuid.uuid4()
    with psycopg.connect(fresh_db.dsn, autocommit=True) as conn:
        conn.execute(
            "insert into users (id, birth_date) values (%s, '1999-01-01')", (user_id,)
        )
        with pytest.raises(psycopg.errors.CheckViolation):
            conn.execute(
                "insert into injuries (user_id, area, status) values (%s, 'sayap', 'nyeri')",
                (user_id,),
            )
