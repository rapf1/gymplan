"""Tests for M4-M6 retroactive review fixes and pending backend items.

Covers:
* 0007_symptoms_idempotency (POST /v1/symptoms client_id dedup + 409 mismatch)
* 0008_hardening_and_fixes (is_account_deleted oracle fix, atomic research block counter)
* GET /v1/consents pagination
* NFR-016 rate limiting (60 req/min/user)
* SAFE-005 protection on statis research arm
* GET /v1/nutrition/target 403 (not 500) on tersembunyi profile with NULL height/weight
* FR-012 explain() formula includes stored correction_kcal
* POST /v1/plans honours statis research arm via apply_arm_to_weekly_sets
* ETH-003 withdraw and ETH-005 adverse-events remain reachable without health consent
* Default Settings().enable_diagnostics is False (fail-closed)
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

from app.config import Settings, load_settings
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


def _client(dsn: str, *, rate_limit_per_minute: int = 60) -> TestClient:
    return TestClient(
        create_app(
            settings=Settings(
                auth_keys={KID: SECRET},
                auth_algorithms=["HS256"],
                database_url=dsn,
                rate_limit_per_minute=rate_limit_per_minute,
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
    with_profile: bool = False,
) -> tuple[TestClient, dict[str, str], uuid.UUID]:
    client = _client(dsn)
    user_id = uuid.uuid4()
    headers = _auth(user_id)
    assert client.post(
        "/v1/age-check", json={"birth_date": "1998-06-01"}, headers=headers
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
    if with_profile:
        assert client.put(
            "/v1/profile",
            json={
                "sex_bmr": "wanita",
                "height_cm": 160 if q7 != "ya" else None,
                "weight_kg": 70.0 if q7 != "ya" else None,
                "work_activity": "duduk",
                "recently_active": True,
                "experience_months": 18,
                "goal": "turun_lemak",
                "training_days": [1, 3, 5, 6],
                "session_minutes": 60,
                "equipment": ["dumbbell"],
                "injuries": [],
                "allergies": [],
                "diet_pattern": "bebas",
                "food_budget_idr": 30000,
            },
            headers=headers,
        ).status_code == 200
    return client, headers, user_id


def test_default_settings_disable_diagnostics_fail_closed():
    assert Settings().enable_diagnostics is False
    loaded = load_settings({})
    assert loaded.enable_diagnostics is False
    assert load_settings({"ENV": "dev"}).enable_diagnostics is True
    assert load_settings({"ENV": "production"}).enable_diagnostics is False


def test_is_account_deleted_blocks_cross_user_oracle(fresh_db):
    alice, bob = uuid.uuid4(), uuid.uuid4()
    with psycopg.connect(fresh_db.dsn, autocommit=False) as conn:
        conn.execute("set local role app_user")
        conn.execute("select set_config('app.user_id', %s, true)", (str(alice),))
        assert conn.execute("select is_account_deleted(%s)", (alice,)).fetchone()[0] is False
        with pytest.raises(psycopg.errors.RaiseException):
            conn.execute("select is_account_deleted(%s)", (bob,))


def test_symptoms_client_id_is_idempotent_and_rejects_mismatch(fresh_db):
    client, headers, user_id = _onboard(fresh_db.dsn)
    cid = str(uuid.uuid4())

    first = client.post(
        "/v1/symptoms",
        json={"client_id": cid, "type": "nyeri_dada"},
        headers=headers,
    )
    assert first.status_code == 201, first.text
    assert first.json()["training_status"] == "ditahan"

    retry = client.post(
        "/v1/symptoms",
        json={"client_id": cid, "type": "nyeri_dada"},
        headers=headers,
    )
    assert retry.status_code == 200, retry.text
    assert retry.json()["duplicate"] is True
    assert retry.json()["training_status"] == "ditahan"

    mismatch = client.post(
        "/v1/symptoms",
        json={"client_id": cid, "type": "pingsan"},
        headers=headers,
    )
    assert mismatch.status_code == 409, mismatch.text
    assert mismatch.json()["error"]["code"] == "IDEMPOTENCY_KEY_REUSED"

    with psycopg.connect(fresh_db.dsn, autocommit=True) as conn:
        # Initial screening + 1 red-flag screening (retry did NOT duplicate).
        s_count = conn.execute(
            "select count(*) from screenings where user_id = %s", (user_id,)
        ).fetchone()[0]
    assert s_count == 2

    exported = client.get("/v1/export", headers=headers)
    assert exported.status_code == 200
    assert len(exported.json()["symptom_reports"]) == 1


def test_consents_endpoint_paginates(fresh_db):
    client, headers, _ = _onboard(fresh_db.dsn)
    client.post(
        "/v1/consents",
        json={"purpose": "research", "doc_version": "2026-12-01"},
        headers=headers,
    )
    page1 = client.get("/v1/consents?limit=2&offset=0", headers=headers)
    assert page1.status_code == 200, page1.text
    body1 = page1.json()
    assert len(body1["consents"]) == 2
    assert body1["pagination"] == {"limit": 2, "offset": 0, "total": 3}

    page2 = client.get("/v1/consents?limit=2&offset=2", headers=headers)
    assert page2.status_code == 200
    assert len(page2.json()["consents"]) == 1
    assert page2.json()["pagination"] == {"limit": 2, "offset": 2, "total": 3}


def test_rate_limit_nfr_016_returns_429_per_user(fresh_db):
    client = _client(fresh_db.dsn, rate_limit_per_minute=3)
    alice_h = _auth(uuid.uuid4())
    bob_h = _auth(uuid.uuid4())

    for _ in range(3):
        assert client.get("/v1/me", headers=alice_h).status_code == 200
    blocked = client.get("/v1/me", headers=alice_h)
    assert blocked.status_code == 429
    assert blocked.json()["error"]["code"] == "RATE_LIMITED"

    # Separate user is unaffected.
    assert client.get("/v1/me", headers=bob_h).status_code == 200


def test_postgres_shared_rate_limit_store_across_instances(fresh_db):
    from app.rate_limit import PostgresRateLimitStore

    store_a = PostgresRateLimitStore(fresh_db.dsn)
    store_b = PostgresRateLimitStore(fresh_db.dsn)
    key = f"user:{uuid.uuid4()}"

    assert store_a.allow(key, limit=2, window_seconds=60, now=0) is True
    assert store_b.allow(key, limit=2, window_seconds=60, now=0) is True
    # Shared counter across two separate store instances blocks the 3rd hit.
    assert store_a.allow(key, limit=2, window_seconds=60, now=0) is False
    assert store_b.allow(f"user:{uuid.uuid4()}", limit=2, window_seconds=60, now=0) is True


def test_safe_005_floor_holds_even_on_static_research_arm(fresh_db):
    client, headers, user_id = _onboard(fresh_db.dsn, research=True, with_profile=True)
    with psycopg.connect(fresh_db.dsn, autocommit=True) as conn:
        conn.execute(
            "insert into research_enrollments (user_id, study_code, arm, stratum, enrolled_at) "
            "values (%s, 'GP-STATIC-SAFE5', 'statis', 'wanita:menengah', now())",
            (user_id,),
        )
    r = client.post(
        "/v1/corrections/evaluate",
        json={
            "week1": {"weighins": [70.0, 70.0, 70.0]},
            "week2": {"weighins": [69.93, 69.93, 69.93]},
            "days_followed": 14,
            "cumulative": 0,
            "current_kcal": 1150,
        },
        headers=headers,
    )
    assert r.status_code == 200, r.text
    assert r.json()["reason"] == "safe_005"
    assert r.json()["new_kcal"] == 1200


def test_hidden_profile_nutrition_target_returns_403_not_500(fresh_db):
    client, headers, _ = _onboard(fresh_db.dsn, q7="ya", with_profile=True)
    r = client.get("/v1/nutrition/target", headers=headers)
    assert r.status_code == 403, r.text
    assert r.json()["error"]["code"] == "STATUS_BLOCKED"


def test_explain_formula_reflects_stored_correction_kcal(fresh_db):
    client, headers, user_id = _onboard(fresh_db.dsn, with_profile=True)
    with psycopg.connect(fresh_db.dsn, autocommit=True) as conn:
        conn.execute(
            "insert into nutrition_targets ("
            "id, user_id, rule_version, inputs, kcal, protein_g, fat_g, carb_g, "
            "fiber_g, water_ml, correction_kcal, valid_from"
            ") values (%s, %s, '1.0.0', '{}', 1690, 112, 47, 205, 32, 2350, -100, '2026-12-29')",
            (uuid.uuid4(), user_id),
        )
    r = client.get("/v1/nutrition/target", headers=headers)
    assert r.status_code == 200, r.text
    tdee_item = next(item for item in r.json()["explain"] if item["item"] == "tdee")
    assert "− 100" in tdee_item["formula"]


def test_research_block_balance_and_static_volume_arm_and_eth_withdraw(fresh_db):
    # 4 participants in same stratum (wanita:menengah) -> exactly 2 adaptif + 2 statis.
    arms = []
    first_client = None
    first_headers = None
    for idx in range(4):
        c, h, uid = _onboard(fresh_db.dsn, research=True, with_profile=True)
        en = c.post("/v1/research/enroll", headers=h)
        assert en.status_code == 201, en.text
        arms.append(en.json()["arm"])
        # Repeat enroll is idempotent (HTTP 200).
        en2 = c.post("/v1/research/enroll", headers=h)
        assert en2.status_code == 200
        assert en2.json()["study_code"] == en.json()["study_code"]
        if idx == 0:
            first_client, first_headers = c, h

        plan = c.post("/v1/plans", headers=h)
        assert plan.status_code == 201, plan.text
        all_sets = [
            item["sets"]
            for sess in plan.json()["sessions"]
            for item in sess["items"]
        ]
        if en.json()["arm"] == "statis":
            # Static arm holds every exercise at base_sets (3 for intermediate); no FR-103 ramp.
            assert max(all_sets) == 3
            assert plan.json()["volume"]["dada"] == 6
        else:
            # Adaptive arm ramps chest toward weekly target 10 (> 6 base).
            assert plan.json()["volume"]["dada"] > 6

    assert arms.count("adaptif") == 2 and arms.count("statis") == 2

    # ETH-003 / ETH-005 stay reachable even after withdrawing health consents.
    assert first_client is not None and first_headers is not None
    consents = first_client.get("/v1/consents", headers=first_headers).json()["consents"]
    for item in consents:
        if item["purpose"] == "cross_border":
            assert first_client.post(
                f"/v1/consents/{item['id']}/withdraw", headers=first_headers
            ).status_code == 200
    assert first_client.post("/v1/research/withdraw", headers=first_headers).status_code == 200
    ae = first_client.post(
        "/v1/research/adverse-events",
        json={
            "occurred_at": "2026-12-29T10:00:00Z",
            "severity": "sedang",
            "related": "belum_dinilai",
            "note": "Pegel berlebih setelah sesi",
        },
        headers=first_headers,
    )
    assert ae.status_code == 201, ae.text
