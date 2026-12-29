"""T-062: research enrollment, stratified block randomization, arms, and AE (PRD L, ETH-001..005).

Rules verified:
* ETH-002: separate active 'research' consent is mandatory before enrolling.
* ETH-003: participant may withdraw anytime without losing core service access.
* ETH-004: server assigns non-predictable study_code + arm ('adaptif' / 'statis')
  via stratified blocks of size 4/6 (sex x experience).
* ETH-005: a serious app-related adverse event pauses the study.
* PRD L3: 'statis' disables FR-207 energy correction and FR-103 volume ramp,
  while ALL SAFE rules (including SAFE-008) stay active.
"""

from __future__ import annotations

import datetime as dt
import secrets
import time
import uuid

import jwt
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


def _onboard(
    client: TestClient,
    *,
    research_consent: bool = True,
    q1: str = "tidak",
    height_cm: int = 170,
    weight_kg: float = 70.0,
) -> tuple[dict[str, str], uuid.UUID]:
    user_id = uuid.uuid4()
    headers = _auth(user_id)
    assert client.post(
        "/v1/age-check", json={"birth_date": "1998-06-01"}, headers=headers
    ).status_code == 200
    purposes = ["service", "cross_border"]
    if research_consent:
        purposes.append("research")
    for p in purposes:
        assert client.post(
            "/v1/consents", json={"purpose": p, "doc_version": "2026-12-01"}, headers=headers
        ).status_code == 201
    answers = {q: "tidak" for q in QUESTIONS}
    answers["q1"] = q1
    assert client.post(
        "/v1/screenings", json={"answers": answers}, headers=headers
    ).status_code == 201
    assert client.put(
        "/v1/profile",
        json={
            "sex_bmr": "pria", "height_cm": height_cm, "weight_kg": weight_kg,
            "work_activity": "duduk", "recently_active": True, "experience_months": 0,
            "goal": "turun_lemak", "training_days": [1, 3, 5], "session_minutes": 60,
            "equipment": ["dumbbell"], "injuries": [],
            "allergies": [], "diet_pattern": "bebas", "food_budget_idr": 30000,
        },
        headers=headers,
    ).status_code == 200
    return headers, user_id


def test_eth_002_requires_separate_research_consent_and_eligibility(fresh_db):
    client = _client(fresh_db.dsn)

    no_consent_h, _ = _onboard(client, research_consent=False)
    r = client.post("/v1/research/enroll", json={}, headers=no_consent_h)
    assert r.status_code == 403, r.text
    assert r.json()["error"]["code"] == "STATUS_BLOCKED"

    # PRD L3 exclusion: Q1-Q10 positive or BMI < 18.5
    q1_h, _ = _onboard(client, research_consent=True, q1="ya")
    assert client.post("/v1/research/enroll", json={}, headers=q1_h).status_code == 403

    # Isolate the Q1-Q10 exclusion specifically: q4 keeps nutrition_status='target',
    # and a doctor's clearance restores training_status='aktif'. Only the explicit
    # PRD L3 Q1-Q10 check can reject this user.
    cleared_h, _ = _onboard(client, research_consent=True)
    scr = client.post(
        "/v1/screenings",
        json={"answers": {**{q: "tidak" for q in QUESTIONS}, "q4": "ya"}},
        headers=cleared_h,
    )
    assert scr.status_code == 201
    cl = client.post(
        "/v1/clearances",
        json={"screening_id": scr.json()["id"], "cleared_on": "2026-12-20"},
        headers=cleared_h,
    )
    assert cl.status_code == 201
    assert cl.json()["training_status"] == "aktif"
    assert cl.json()["nutrition_status"] == "target"
    rejected_cleared = client.post("/v1/research/enroll", json={}, headers=cleared_h)
    assert rejected_cleared.status_code == 403
    assert "Q1-Q10" in rejected_cleared.json()["error"]["message"]

    low_bmi_h, _ = _onboard(client, research_consent=True, height_cm=180, weight_kg=55.0)
    assert client.post("/v1/research/enroll", json={}, headers=low_bmi_h).status_code == 403


def test_block_randomization_and_static_arm_rules_keep_safe_active():
    from app.domain.research import (
        apply_arm_to_correction,
        apply_arm_to_weekly_sets,
        generate_block_arm,
    )

    # Stratified block balance (1:1 over a block of 4)
    arms = [generate_block_arm(stratum="pria:pemula", position=i, seed="study-1") for i in range(4)]
    assert sorted(arms) == ["adaptif", "adaptif", "statis", "statis"]

    # PRD L3: static disables FR-207 correction (-100 -> 0) and FR-103 volume ramp.
    assert apply_arm_to_correction("statis", -100, "ok") == (0, "statis")
    assert apply_arm_to_correction("adaptif", -100, "ok") == (-100, "ok")
    # SAFE-008 (+200) and SAFE-007 STAY ACTIVE in the static arm!
    assert apply_arm_to_correction("statis", 200, "safe_008") == (200, "safe_008")
    assert apply_arm_to_correction("statis", 0, "safe_007") == (0, "safe_007")
    assert apply_arm_to_weekly_sets("statis", base_sets=6, adaptive_sets=10) == 6
    assert apply_arm_to_weekly_sets("adaptif", base_sets=6, adaptive_sets=10) == 10


def test_enroll_withdraw_and_eth_005_serious_ae_pauses_study(fresh_db):
    client = _client(fresh_db.dsn)
    headers, _uid = _onboard(client, research_consent=True)

    enrolled = client.post("/v1/research/enroll", json={}, headers=headers)
    assert enrolled.status_code == 201, enrolled.text
    body = enrolled.json()
    assert body["arm"] in ("adaptif", "statis")
    assert body["study_code"].startswith("GP-")
    assert body["stratum"] == "pria:pemula"

    # ETH-005: serious app-related AE pauses enrollment/study immediately.
    ae = client.post(
        "/v1/research/adverse-events",
        json={
            "occurred_at": "2026-12-29T10:00:00+07:00",
            "severity": "serius",
            "related": "ya",
            "note": "Cedera serius saat mengikuti saran latihan.",
        },
        headers=headers,
    )
    assert ae.status_code == 201, ae.text
    assert ae.json()["study_paused"] is True

    # ETH-003: withdrawing leaves core service intact.
    w = client.post("/v1/research/withdraw", headers=headers)
    assert w.status_code == 200, w.text
    assert w.json()["withdrawn_at"] is not None
    assert client.get("/v1/nutrition/target", headers=headers).status_code == 200
