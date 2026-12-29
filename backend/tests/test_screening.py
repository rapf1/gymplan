"""T-013: screening Q1-Q10 and access status (FR-002, SAFE-002).

Covers UT-08..UT-12 and TC-002 from the PRD. The table in PRD C1 is the single
source of truth for each question's effect, so the implementation is a direct
transcription and these tests pin every row.
"""

from __future__ import annotations

import datetime as dt
import time
import uuid

import jwt
import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app

SECRET = b"screening-test-secret-0123456789ab"
KID = "test"
NOW = int(time.time())
PINNED_TODAY = dt.date(2026, 12, 29)

QUESTIONS = [f"q{i}" for i in range(1, 11)]


@pytest.fixture(autouse=True)
def _pin_clock(monkeypatch):
    from app.api import age as age_module

    monkeypatch.setattr(age_module, "today_utc", lambda: PINNED_TODAY)


def _client(dsn):
    return TestClient(
        create_app(settings=Settings(auth_keys={KID: SECRET}, auth_algorithms=["HS256"],
                                     database_url=dsn)),
        raise_server_exceptions=False,
    )


def _token(user_id: uuid.UUID) -> str:
    return jwt.encode({"sub": str(user_id), "iat": NOW, "exp": NOW + 3600}, SECRET,
                      algorithm="HS256", headers={"kid": KID})


def _all_no(**over):
    answers = {q: "tidak" for q in QUESTIONS}
    answers.update(over)
    return answers


def _setup(dsn):
    """Adult user with both health consents already granted."""
    user_id = uuid.uuid4()
    client = _client(dsn)
    auth = {"Authorization": f"Bearer {_token(user_id)}"}

    assert client.post("/v1/age-check", json={"birth_date": "2000-01-01"},
                       headers=auth).json()["eligible"] is True
    for purpose in ("service", "cross_border"):
        assert client.post("/v1/consents",
                           json={"purpose": purpose, "doc_version": "2026-12-01"},
                           headers=auth).status_code == 201
    return client, auth


def _screen(client, auth, answers):
    return client.post("/v1/screenings", json={"answers": answers}, headers=auth)


# ------------------------------------------------------- UT-08..UT-12 (PRD F8)


def test_all_no_is_active_and_targeted(fresh_db):
    client, auth = _setup(fresh_db.dsn)
    r = _screen(client, auth, _all_no())
    assert r.status_code == 201, r.text
    assert r.json()["training_status"] == "aktif"
    assert r.json()["nutrition_status"] == "target"


@pytest.mark.parametrize("q, expected_gizi", [
    ("q1", "tanpa_target"), ("q2", "tanpa_target"), ("q3", "tanpa_target"),
    ("q4", "target"), ("q6", "tanpa_target"), ("q8", "tanpa_target"),
    ("q9", "target"), ("q10", "tanpa_target"),
])
def test_held_questions(fresh_db, q, expected_gizi):
    """Every 'ditahan' row of PRD C1."""
    client, auth = _setup(fresh_db.dsn)
    r = _screen(client, auth, _all_no(**{q: "ya"}))
    assert r.status_code == 201, r.text
    assert r.json()["training_status"] == "ditahan"
    assert r.json()["nutrition_status"] == expected_gizi


@pytest.mark.parametrize("q, expected_latihan, expected_gizi", [
    ("q5", "nonaktif", "tersembunyi"),
    ("q7", "ditahan", "tersembunyi"),
])
def test_hidden_and_inactive_questions(fresh_db, q, expected_latihan, expected_gizi):
    client, auth = _setup(fresh_db.dsn)
    r = _screen(client, auth, _all_no(**{q: "ya"}))
    assert r.status_code == 201, r.text
    assert r.json()["training_status"] == expected_latihan
    assert r.json()["nutrition_status"] == expected_gizi


def test_ut_10_q4_and_q7_yield_held_hidden(fresh_db):
    """UT-10."""
    client, auth = _setup(fresh_db.dsn)
    r = _screen(client, auth, _all_no(q4="ya", q7="ya"))
    assert r.json()["training_status"] == "ditahan"
    assert r.json()["nutrition_status"] == "tersembunyi"


def test_ut_11_q1_with_clearance_is_active_without_target(fresh_db):
    """UT-11: Q1 yes -> aktif after clearance, but nutrition stays tanpa_target.

    SAFE-003 opens the *training* hold only; it never restores a nutrition
    target, which is why the two statuses can disagree here.
    """
    user_id = uuid.uuid4()
    client = _client(fresh_db.dsn)
    auth = {"Authorization": f"Bearer {_token(user_id)}"}
    assert client.post("/v1/age-check", json={"birth_date": "2000-01-01"},
                       headers=auth).json()["eligible"] is True
    for purpose in ("service", "cross_border"):
        client.post("/v1/consents", json={"purpose": purpose, "doc_version": "2026-12-01"},
                    headers=auth)

    r = _screen(client, auth, _all_no(q1="ya"))
    assert r.json()["training_status"] == "ditahan"
    screening_id = r.json()["id"]

    c = client.post("/v1/clearances",
                    json={"screening_id": screening_id, "cleared_on": "2026-12-01"},
                    headers=auth)
    assert c.status_code == 201, c.text
    assert c.json()["training_status"] == "aktif"
    assert c.json()["nutrition_status"] == "tanpa_target"


def test_ut_12_pregnancy_is_never_cleared(fresh_db):
    """UT-12: Q5 yes, even with a clearance, stays nonaktif/tersembunyi."""
    user_id = uuid.uuid4()
    client = _client(fresh_db.dsn)
    auth = {"Authorization": f"Bearer {_token(user_id)}"}
    assert client.post("/v1/age-check", json={"birth_date": "2000-01-01"},
                       headers=auth).json()["eligible"] is True
    for purpose in ("service", "cross_border"):
        client.post("/v1/consents", json={"purpose": purpose, "doc_version": "2026-12-01"},
                    headers=auth)

    r = _screen(client, auth, _all_no(q5="ya"))
    assert r.json()["training_status"] == "nonaktif"
    assert r.json()["nutrition_status"] == "tersembunyi"

    c = client.post("/v1/clearances",
                    json={"screening_id": r.json()["id"], "cleared_on": "2026-12-01"},
                    headers=auth)
    # A doctor's note cannot override a pregnancy hold (SAFE-003 vs Q5).
    assert c.status_code == 400, c.text
    assert client.get("/v1/screenings/current", headers=auth).json()[
        "training_status"] == "nonaktif"


def test_pregnancy_blocks_clearance_even_though_it_also_holds_training(fresh_db):
    """Isolates is_clearable's own Q5 rule from the status check.

    Q5 also marks the row 'nonaktif', so the status test alone would reject it
    and hide a broken is_clearable. This calls the rule directly with a
    'ditahan' status, which is exactly the state the shortcut would let through.
    """
    from app.domain.screening import is_clearable

    assert is_clearable("ditahan", {"q1": "ya", "q5": "tidak"}) is True
    assert is_clearable("ditahan", {"q1": "ya", "q5": "ya"}) is False
    assert is_clearable("nonaktif", {"q5": "tidak"}) is False
    assert is_clearable("aktif", {"q5": "tidak"}) is False


# ------------------------------------------------------ SAFE-002 strictest wins


def test_safe_002_strictest_status_wins(fresh_db):
    """Several answers with different effects -> the strictest combination."""
    client, auth = _setup(fresh_db.dsn)
    # q4 -> ditahan, q7 -> ditahan/+tersembunyi, q5 -> nonaktif/tersembunyi.
    r = _screen(client, auth, _all_no(q4="ya", q7="ya", q5="ya"))
    assert r.status_code == 201, r.text
    assert r.json()["training_status"] == "nonaktif"
    assert r.json()["nutrition_status"] == "tersembunyi"


def test_unanswered_counts_as_yes(fresh_db):
    """PRD C1: 'tidak ingin menjawab' is treated as 'ya'."""
    client, auth = _setup(fresh_db.dsn)
    r = _screen(client, auth, _all_no(q3="tidak_ingin_menjawab"))
    assert r.status_code == 201, r.text
    assert r.json()["training_status"] == "ditahan"


# --------------------------------------------------------------- TC-002


def test_tc_002_q3_blocks_plan_creation(fresh_db):
    """TC-002: Q3 yes -> ditahan, and POST /v1/plans answers 403."""
    client, auth = _setup(fresh_db.dsn)
    r = _screen(client, auth, _all_no(q3="ya"))
    assert r.json()["training_status"] == "ditahan"

    plan = client.post("/v1/plans", json={}, headers=auth)
    assert plan.status_code == 403, plan.text
    assert plan.json()["error"]["code"] == "STATUS_BLOCKED"


# --------------------------------------------------------------- guards


def test_screening_requires_consent(fresh_db):
    """FR-001: no health questions without the two health consents."""
    user_id = uuid.uuid4()
    client = _client(fresh_db.dsn)
    auth = {"Authorization": f"Bearer {_token(user_id)}"}
    client.post("/v1/age-check", json={"birth_date": "2000-01-01"}, headers=auth)

    r = _screen(client, auth, _all_no())
    assert r.status_code == 403, r.text
    assert r.json()["error"]["code"] == "STATUS_BLOCKED"


def test_incomplete_answers_are_400_invalid_field(fresh_db):
    client, auth = _setup(fresh_db.dsn)
    answers = _all_no()
    del answers["q5"]
    r = _screen(client, auth, answers)
    assert r.status_code == 400, r.text
    assert r.json()["error"]["code"] == "INVALID_FIELD"
    assert r.json()["error"]["field"] == "answers"


def test_unknown_answer_value_is_400(fresh_db):
    client, auth = _setup(fresh_db.dsn)
    r = _screen(client, auth, _all_no(q1="mungkin"))
    assert r.status_code == 400, r.text
    assert r.json()["error"]["code"] == "INVALID_FIELD"


def test_scores_are_never_logged(fresh_db, caplog):
    """NFR-017: screening answers must never reach the logs."""
    import logging

    client, auth = _setup(fresh_db.dsn)
    logging.getLogger("httpx2").disabled = True
    try:
        with caplog.at_level(logging.DEBUG):
            _screen(client, auth, _all_no(q3="ya"))
    finally:
        logging.getLogger("httpx2").disabled = False

    ours = [r.getMessage() for r in caplog.records if r.name.startswith("gymplan")]
    assert ours, "tidak ada log aplikasi; asersi jadi hampa"
    blob = "\n".join(ours)
    assert "q3" not in blob, "jawaban skrining bocor ke log"
    assert "ya" not in blob.replace("gymplan", "")
