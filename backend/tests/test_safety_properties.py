"""T-060: 10,000 random safety properties and cross-user isolation (PRD I8).

Checks:
* SAFE-005 (floor 1500/1200 kcal), SAFE-006 (max deficit 500 kcal),
  SAFE-007 (BMI < 18.5 -> no deficit), and carb_g >= 0 across 10,000 valid profiles.
* Cross-user access denied across plan items, consents, objections, exports, and body metrics.
* NFR-014: spoofed user_id in DELETE /v1/account rejected.
"""

from __future__ import annotations

import datetime as dt
import random
import secrets
import time
import uuid

import jwt
import psycopg
import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.engine.nutrition import FLOOR_KCAL, round_half_up, target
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


def test_i8_10000_random_valid_profiles_hold_safe_005_006_007_and_nonneg_carb():
    rng = random.Random(20261229)
    sexes = ("pria", "wanita")
    works = ("duduk", "berdiri", "fisik")
    goals = ("naik_otot", "turun_lemak", "kekuatan")

    for i in range(10_000):
        sex = rng.choice(sexes)
        age = rng.randint(19, 60)
        height_cm = rng.randint(130, 220)
        weight_kg = round(rng.uniform(35.0, 250.0), 1)
        work = rng.choice(works)
        days = rng.randint(2, 6)
        goal = rng.choice(goals)

        res = target(sex, age, height_cm, weight_kg, work, days, goal)

        # SAFE-005: hard floor
        assert res["kcal"] >= FLOOR_KCAL[sex], f"#{i} SAFE-005 violated: {res}"
        # Macros sanity: carbs never negative
        assert res["carb_g"] >= 0, f"#{i} negative carbs: {res}"

        # SAFE-006: deficit never exceeds 500 kcal (rounded to 10 kcal grid)
        if goal == "turun_lemak":
            tdee_r = round_half_up(res["tdee"], 10)
            assert res["kcal"] >= max(FLOOR_KCAL[sex], tdee_r - 500), (
                f"#{i} SAFE-006 violated: tdee={res['tdee']} kcal={res['kcal']}"
            )
            # SAFE-007: BMI < 18.5 never receives a deficit below maintenance
            if res["bmi"] < 18.5:
                assert res["kcal"] >= max(FLOOR_KCAL[sex], tdee_r), (
                    f"#{i} SAFE-007 violated: bmi={res['bmi']} "
                    f"tdee={res['tdee']} kcal={res['kcal']}"
                )


def test_i8_cross_user_access_denied_across_endpoints(fresh_db):
    reviewer_id = uuid.uuid4()
    with psycopg.connect(fresh_db.dsn, autocommit=True) as conn:
        conn.execute(
            "insert into users (id, birth_date, role) values (%s, '1990-01-01', 'reviewer')",
            (reviewer_id,),
        )
        conn.execute(
            "insert into exercises ("
            "id, name_id, instructions_id, pattern, primary_muscle, secondary_muscles, "
            "equipment, level, excluded_areas, source, reviewed_by, reviewed_at"
            ") values ('db_press', 'DB Press', 'Dorong.', 'h_push', 'dada', '{}', "
            "'dumbbell', 'pemula', '{}', 'test', %s, '2026-12-01T00:00:00Z')",
            (reviewer_id,),
        )

    client = _client(fresh_db.dsn)
    user_a = uuid.uuid4()
    user_b = uuid.uuid4()
    ha = _auth(user_a)
    hb = _auth(user_b)

    for h, wt in ((ha, 70.0), (hb, 88.0)):
        client.post("/v1/age-check", json={"birth_date": "1998-06-01"}, headers=h)
        for p in ("service", "cross_border"):
            client.post("/v1/consents", json={"purpose": p, "doc_version": "2026-12-01"}, headers=h)
        client.post("/v1/screenings", json={"answers": {q: "tidak" for q in QUESTIONS}}, headers=h)
        client.put(
            "/v1/profile",
            json={
                "sex_bmr": "pria", "height_cm": 170, "weight_kg": wt,
                "work_activity": "duduk", "recently_active": True, "experience_months": 0,
                "goal": "naik_otot", "training_days": [1, 3, 5], "session_minutes": 60,
                "equipment": ["dumbbell"], "injuries": [],
                "allergies": [], "diet_pattern": "bebas", "food_budget_idr": 30000,
            },
            headers=h,
        )
        client.post(
            "/v1/body-metrics",
            json={"measured_on": "2026-12-29", "weight_kg": wt, "confirmed": False},
            headers=h,
        )
        client.post(
            "/v1/objections",
            json={"subject": f"subjek {wt}", "reason": "Alasan uji isolasi lintas pengguna."},
            headers=h,
        )

    # Seed a plan item owned by user A
    plan_id, sess_id, item_id = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    with psycopg.connect(fresh_db.dsn, autocommit=True) as conn:
        conn.execute(
            "insert into plans (id, user_id, rule_version, status) "
            "values (%s, %s, '1.0.0', 'aktif')",
            (plan_id, user_a),
        )
        conn.execute(
            "insert into plan_sessions (id, plan_id, queue_order, template) "
            "values (%s, %s, 0, 'full_a')",
            (sess_id, plan_id),
        )
        conn.execute(
            "insert into plan_items (id, plan_session_id, position, exercise_id, "
            "sets, rep_low, rep_high, rir_min, rest_seconds) "
            "values (%s, %s, 0, 'db_press', 3, 8, 12, 2, 90)",
            (item_id, sess_id),
        )

    a_consent_id = client.get("/v1/consents", headers=ha).json()["consents"][0]["id"]

    # User B cannot read/mutate A's plan item or withdraw A's consent.
    assert client.get(f"/v1/plan-items/{item_id}/substitutes", headers=hb).status_code == 404
    assert client.patch(
        f"/v1/plan-items/{item_id}", json={"exercise_id": "db_press"}, headers=hb
    ).status_code == 404
    assert client.post(f"/v1/consents/{a_consent_id}/withdraw", headers=hb).status_code == 404

    # User B's export and lists never leak user A's id or data.
    b_export = str(client.get("/v1/export", headers=hb).json())
    assert str(user_a) not in b_export
    assert "70.0" not in b_export
    assert len(client.get("/v1/body-metrics", headers=hb).json()["items"]) == 1
    assert client.get("/v1/body-metrics", headers=hb).json()["items"][0]["weight_kg"] == 88.0
    assert "70.0" not in str(client.get("/v1/objections", headers=hb).json())

    # Spoofed user_id in DELETE /v1/account rejected (NFR-014).
    spoof = client.request(
        "DELETE", "/v1/account", json={"confirm": True, "user_id": str(user_a)}, headers=hb
    )
    assert spoof.status_code == 400
    assert spoof.json()["error"]["code"] == "INVALID_FIELD"
    assert client.get("/v1/me", headers=ha).status_code == 200
