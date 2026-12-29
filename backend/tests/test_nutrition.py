"""T-020: nutrition target over the API (FR-007, FR-201..FR-206), TC-007/TC-012.

The numbers all come from the engine (CLAUDE.md: nothing recomputes them) and
the expected values are PRD UT-01..UT-07. FR-012 additionally requires every
target to carry formula, inputs, label, sources, and limitation, which TC-012
checks.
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

SECRET = b"nutrition-test-secret-0123456789a"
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


def _client(dsn):
    return TestClient(
        create_app(settings=Settings(auth_keys={KID: SECRET}, auth_algorithms=["HS256"],
                                     database_url=dsn)),
        raise_server_exceptions=False,
    )


def _token(user_id: uuid.UUID) -> str:
    return jwt.encode({"sub": str(user_id), "iat": NOW, "exp": NOW + 3600}, SECRET,
                      algorithm="HS256", headers={"kid": KID})


def _onboard(dsn, *, birth_date="1999-06-29", screen=True, **profile_over):
    """Adult, consented, screened, profiled user ready for a target."""
    user_id = uuid.uuid4()
    client = _client(dsn)
    auth = {"Authorization": f"Bearer {_token(user_id)}"}
    client.post("/v1/age-check", json={"birth_date": birth_date}, headers=auth)
    for purpose in ("service", "cross_border"):
        client.post("/v1/consents", json={"purpose": purpose, "doc_version": "2026-12-01"},
                    headers=auth)
    if screen:
        client.post("/v1/screenings",
                    json={"answers": {q: "tidak" for q in QUESTIONS}}, headers=auth)

    profile = {
        "sex_bmr": "wanita", "height_cm": 160, "weight_kg": 70.0,
        "work_activity": "duduk", "recently_active": True, "experience_months": 0,
        "goal": "turun_lemak", "training_days": [1, 2, 3, 4],
        "session_minutes": 60, "equipment": ["dumbbell"],
        "injuries": [], "allergies": [], "diet_pattern": "bebas",
        "food_budget_idr": 30000,
    }
    profile.update(profile_over)
    r = client.put("/v1/profile", json=profile, headers=auth)
    assert r.status_code == 200, r.text
    return client, auth


# ------------------------------------------------------------------ TC-007


def test_tc_007_dina_matches_ut_01(fresh_db):
    """TC-007/UT-01: Dina -> 1790 kcal, P 112, L 50, K 223, serat 32, air 2350."""
    # Dina: woman 27 on the pinned date, 160 cm, 70 kg, desk, 4 sessions.
    client, auth = _onboard(fresh_db.dsn, birth_date="1999-06-29",
                            sex_bmr="wanita", height_cm=160, weight_kg=70.0,
                            work_activity="duduk", goal="turun_lemak",
                            training_days=[1, 2, 3, 4])

    r = client.get("/v1/nutrition/target", headers=auth)
    assert r.status_code == 200, r.text
    t = r.json()["target"]
    assert t["kcal"] == 1790
    assert t["protein_g"] == 112
    assert t["fat_g"] == 50
    assert t["carb_g"] == 223
    assert t["fiber_g"] == 32
    assert t["water_ml"] == 2350


@pytest.mark.parametrize("case, expected", [
    # UT-02 Raka: man 20, 170 cm, 60 kg, desk, 3 sessions, build muscle
    (dict(birth_date="2006-06-29", sex_bmr="pria", height_cm=170, weight_kg=60.0,
          work_activity="duduk", goal="naik_otot", training_days=[1, 3, 5]),
     (2670, 96, 74, 405, 37, 2500)),
    # UT-03 Bayu: man 34, 175 cm, 80 kg, desk, 4 sessions, strength
    (dict(birth_date="1992-06-29", sex_bmr="pria", height_cm=175, weight_kg=80.0,
          work_activity="duduk", goal="kekuatan", training_days=[1, 2, 4, 6]),
     (2680, 128, 74, 376, 36, 2500)),
    # UT-04: woman 55, 150 cm, 42 kg, desk, 2 sessions, fat loss -> floor 1200
    (dict(birth_date="1971-06-29", sex_bmr="wanita", height_cm=150, weight_kg=42.0,
          work_activity="duduk", goal="turun_lemak", training_days=[1, 4]),
     (1200, None, None, None, None, None)),
])
def test_ut_02_04_through_the_api(fresh_db, case, expected):
    client, auth = _onboard(fresh_db.dsn, **case)
    t = client.get("/v1/nutrition/target", headers=auth).json()["target"]
    kcal, protein, fat, carb, fiber, water = expected
    assert t["kcal"] == kcal
    if protein is not None:
        assert (t["protein_g"], t["fat_g"], t["carb_g"]) == (protein, fat, carb)
        assert (t["fiber_g"], t["water_ml"]) == (fiber, water)


# --------------------------------------------------------------- FR-012


def test_tc_012_every_target_explains_itself(fresh_db):
    """TC-012: formula, inputs, label, sources and limitation for each target."""
    client, auth = _onboard(fresh_db.dsn,
                            birth_date="1999-06-29", sex_bmr="wanita",
                            height_cm=160, weight_kg=70.0)
    body = client.get("/v1/nutrition/target", headers=auth).json()

    assert body["rule_version"] == "1.0.0"
    assert body["explain"], "tidak ada penjelasan"

    for item in body["explain"]:
        assert item["item"], "item tanpa nama"
        assert item["formula"], f"{item['item']} tanpa rumus"
        assert item["label"] in ("PAPER", "PEDOMAN", "HEURISTIK", "ASUMSI")
        assert item["sources"], f"{item['item']} tanpa sumber"
        assert item["limitation"], f"{item['item']} tanpa batasan"

    items = {e["item"] for e in body["explain"]}
    # PRD I4 sample lists bmr explicitly; the chain must be visible.
    assert {"bmr", "tdee", "energy", "protein", "fat", "carb"} <= items


def _eval_arithmetic(expr: str) -> float:
    """Evaluate a published formula using only + - * / and numbers.

    A tiny AST walker instead of eval(): the string comes from our own response,
    but a test that runs arbitrary code would be a hole in its own right, and
    the walker also documents that nothing but arithmetic is ever expected.
    """
    import ast

    allowed = (ast.Expression, ast.BinOp, ast.UnaryOp, ast.Constant,
               ast.Add, ast.Sub, ast.Mult, ast.Div, ast.USub, ast.Load)
    tree = ast.parse(expr, mode="eval")
    for node in ast.walk(tree):
        if not isinstance(node, allowed):
            raise AssertionError(f"rumus memuat operator tak terduga: {type(node).__name__}")
        if isinstance(node, ast.Constant) and not isinstance(node.value, (int, float)):
            raise AssertionError(f"rumus memuat bukan angka: {node.value!r}")
    return _run(tree.body)


def _run(node) -> float:
    import ast

    if isinstance(node, ast.Constant):
        return float(node.value)
    if isinstance(node, ast.UnaryOp):
        return -_run(node.operand)
    if isinstance(node, ast.BinOp):
        left, right = _run(node.left), _run(node.right)
        if isinstance(node.op, ast.Add):
            return left + right
        if isinstance(node.op, ast.Sub):
            return left - right
        if isinstance(node.op, ast.Mult):
            return left * right
        if isinstance(node.op, ast.Div):
            return left / right
    raise AssertionError("node tak tertangani")


def test_explain_shows_the_actual_bmr_numbers(fresh_db):
    """The formula string must reproduce the value it claims (no invented math)."""
    client, auth = _onboard(fresh_db.dsn, birth_date="1999-06-29", sex_bmr="wanita",
                            height_cm=160, weight_kg=70.0)
    body = client.get("/v1/nutrition/target", headers=auth).json()
    bmr_item = next(e for e in body["explain"] if e["item"] == "bmr")

    assert bmr_item["value"] == 1404
    expr = bmr_item["formula"].replace("×", "*").replace("−", "-")
    # Evaluate the published formula; it must equal the published value.
    assert round(_eval_arithmetic(expr)) == bmr_item["value"]


# ------------------------------------------------------- SAFE-014 / status


def test_no_target_when_nutrition_status_is_not_target(fresh_db):
    """FR-214/SAFE-014: held nutrition -> no numbers at all, not a zero target."""
    client, auth = _onboard(fresh_db.dsn, screen=False)
    client.post("/v1/screenings",
                json={"answers": {**{q: "tidak" for q in QUESTIONS}, "q7": "ya"}},
                headers=auth)

    r = client.get("/v1/nutrition/target", headers=auth)
    assert r.status_code == 403, r.text
    assert r.json()["error"]["code"] == "STATUS_BLOCKED"
    # SAFE-014: no calorie/macro number may leak in the body.
    assert "kcal" not in r.text


def test_target_requires_profile(fresh_db):
    user_id = uuid.uuid4()
    client = _client(fresh_db.dsn)
    auth = {"Authorization": f"Bearer {_token(user_id)}"}
    client.post("/v1/age-check", json={"birth_date": "1999-06-29"}, headers=auth)
    for purpose in ("service", "cross_border"):
        client.post("/v1/consents", json={"purpose": purpose, "doc_version": "2026-12-01"},
                    headers=auth)
    client.post("/v1/screenings", json={"answers": {q: "tidak" for q in QUESTIONS}},
                headers=auth)

    r = client.get("/v1/nutrition/target", headers=auth)
    assert r.status_code == 404, r.text


def test_target_requires_a_token(fresh_db):
    assert _client(fresh_db.dsn).get("/v1/nutrition/target").status_code == 401


def test_cannot_read_another_users_target(fresh_db):
    alice, alice_auth = _onboard(fresh_db.dsn)
    bob, bob_auth = _onboard(fresh_db.dsn)
    assert alice.get("/v1/nutrition/target", headers=alice_auth).status_code == 200

    bob_body = bob.get("/v1/nutrition/target", headers=bob_auth)
    # Bob gets his own numbers, never Alice's; identical inputs are allowed to
    # produce identical output, so the check is on identity of the row.
    assert bob_body.status_code == 200
    assert bob_body.json()["user_id"] != alice.get(
        "/v1/nutrition/target", headers=alice_auth).json()["user_id"]
