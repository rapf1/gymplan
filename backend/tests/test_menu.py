"""T-042: daily menu builder matching target, allergies, and budget (FR-008, FR-211..214, TC-008).

Uses synthetic food fixtures only (no real TKPI data before DEP-003 permission).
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


def _synthetic_catalog() -> list[dict[str, object]]:
    return [
        {
            "id": "nasi_putih", "name_id": "Nasi Putih", "role": "pokok",
            "portion_g": 150, "portion_label": "1 porsi", "kcal": 200,
            "protein_g": 4, "fat_g": 0.5, "carb_g": 44,
            "allergens": [], "diet_tags": ["vegetarian", "vegan"],
            "price_idr": 4000, "surveyed_on": dt.date(2026, 12, 1),
            "source": "synthetic", "license_note": "synthetic fixture",
        },
        {
            "id": "ubi_kukus", "name_id": "Ubi Kukus", "role": "pokok",
            "portion_g": 150, "portion_label": "1 porsi", "kcal": 180,
            "protein_g": 3, "fat_g": 0.3, "carb_g": 41,
            "allergens": [], "diet_tags": ["vegetarian", "vegan"],
            "price_idr": 5000, "surveyed_on": dt.date(2026, 8, 1),  # stale >90d
            "source": "synthetic", "license_note": "synthetic fixture",
        },
        {
            "id": "ayam_dada", "name_id": "Dada Ayam Rebus", "role": "lauk",
            "portion_g": 120, "portion_label": "1 potong", "kcal": 210,
            "protein_g": 34, "fat_g": 5, "carb_g": 0,
            "allergens": [], "diet_tags": [],
            "price_idr": 12000, "surveyed_on": dt.date(2026, 12, 1),
            "source": "synthetic", "license_note": "synthetic fixture",
        },
        {
            "id": "tempe_kukus", "name_id": "Tempe Kukus", "role": "lauk",
            "portion_g": 100, "portion_label": "2 potong", "kcal": 190,
            "protein_g": 19, "fat_g": 9, "carb_g": 10,
            "allergens": ["kedelai"], "diet_tags": ["vegetarian", "vegan"],
            "price_idr": 5000, "surveyed_on": dt.date(2026, 12, 1),
            "source": "synthetic", "license_note": "synthetic fixture",
        },
        {
            "id": "udang_rebus", "name_id": "Udang Rebus", "role": "lauk",
            "portion_g": 100, "portion_label": "1 porsi", "kcal": 120,
            "protein_g": 24, "fat_g": 1, "carb_g": 0,
            "allergens": ["udang dan kerang"], "diet_tags": [],
            "price_idr": 3000, "surveyed_on": dt.date(2026, 12, 1),  # cheapest bait!
            "source": "synthetic", "license_note": "synthetic fixture",
        },
        {
            "id": "lauk_misteri", "name_id": "Lauk Tanpa Label", "role": "lauk",
            "portion_g": 100, "portion_label": "1 porsi", "kcal": 200,
            "protein_g": 30, "fat_g": 5, "carb_g": 0,
            "allergens": None, "diet_tags": [],
            "price_idr": 2000, "surveyed_on": dt.date(2026, 12, 1),  # even cheaper bait!
            "source": "synthetic", "license_note": "synthetic fixture",
        },
        {
            "id": "tumis_kangkung", "name_id": "Tumis Kangkung", "role": "sayur",
            "portion_g": 100, "portion_label": "1 mangkuk", "kcal": 60,
            "protein_g": 3, "fat_g": 2, "carb_g": 6,
            "allergens": [], "diet_tags": ["vegetarian", "vegan"],
            "price_idr": 4000, "surveyed_on": dt.date(2026, 12, 1),
            "source": "synthetic", "license_note": "synthetic fixture",
        },
        {
            "id": "pisang", "name_id": "Pisang", "role": "camilan",
            "portion_g": 100, "portion_label": "1 buah", "kcal": 90,
            "protein_g": 1, "fat_g": 0.3, "carb_g": 23,
            "allergens": [], "diet_tags": ["vegetarian", "vegan"],
            "price_idr": 2500, "surveyed_on": dt.date(2026, 12, 1),
            "source": "synthetic", "license_note": "synthetic fixture",
        },
    ]


def test_tc_008_shrimp_allergy_never_appears_across_1000_generated_menus():
    """TC-008 + FR-008 + FR-209: 1,000 random targets never include shrimp or NULL allergens."""
    from app.domain.menu import build_daily_menu

    catalog = _synthetic_catalog()
    rng = random.Random(42)
    forbidden = {"udang_rebus", "lauk_misteri"}

    for _ in range(1000):
        target_kcal = rng.randint(1500, 2600)
        target_protein = rng.randint(85, 140)
        budget = rng.randint(25000, 120000)
        menu = build_daily_menu(
            catalog,
            target_kcal=target_kcal,
            target_protein_g=target_protein,
            budget_idr=budget,
            user_allergies=["udang dan kerang"],
            diet_pattern="bebas",
            today=PINNED_TODAY,
        )
        assert menu is not None
        assert len(menu["meals"]) == 3
        for meal in menu["meals"]:
            roles = [it["role"] for it in meal["items"]]
            assert "pokok" in roles and "lauk" in roles and "sayur" in roles
            for it in meal["items"]:
                assert it["food_id"] not in forbidden
                assert (it["portions"] * 2) % 1 == 0  # multiples of 0.5
        assert 0.9 * target_kcal <= menu["total_kcal"] <= 1.1 * target_kcal
        assert menu["total_protein_g"] >= 0.9 * target_protein


def test_fr_213_insufficient_budget_returns_cheapest_feasible_with_shortfall():
    from app.domain.menu import build_daily_menu

    catalog = _synthetic_catalog()
    menu = build_daily_menu(
        catalog,
        target_kcal=1800,
        target_protein_g=110,
        budget_idr=20000,
        user_allergies=["udang dan kerang"],
        diet_pattern="bebas",
        today=PINNED_TODAY,
    )
    assert menu is not None
    assert menu["within_budget"] is False
    assert menu["shortfall_idr"] == menu["total_idr"] - 20000
    assert menu["shortfall_idr"] > 0


def test_api_13_creates_persisted_menu_and_blocks_disallowed_statuses(fresh_db):
    from app.domain.foods import import_foods

    catalog = _synthetic_catalog()
    with psycopg.connect(fresh_db.dsn, autocommit=True) as conn:
        import_foods(conn, catalog)
        for row in catalog:
            conn.execute(
                "insert into food_prices (food_id, city, price_idr, surveyed_on) "
                "values (%s, 'Jakarta', %s, %s)",
                (row["id"], row["price_idr"], row["surveyed_on"]),
            )

    user_id = uuid.uuid4()
    client = _client(fresh_db.dsn)
    headers = _auth(user_id)
    client.post("/v1/age-check", json={"birth_date": "1999-06-29"}, headers=headers)
    for purpose in ("service", "cross_border"):
        client.post(
            "/v1/consents", json={"purpose": purpose, "doc_version": "2026-12-01"}, headers=headers
        )
    client.post(
        "/v1/screenings", json={"answers": {q: "tidak" for q in QUESTIONS}}, headers=headers
    )
    client.put(
        "/v1/profile",
        json={
            "sex_bmr": "wanita", "height_cm": 160, "weight_kg": 70.0,
            "work_activity": "duduk", "recently_active": True, "experience_months": 0,
            "goal": "turun_lemak", "training_days": [1, 3, 5, 6], "session_minutes": 60,
            "equipment": ["dumbbell"], "injuries": [],
            "allergies": ["udang dan kerang"], "diet_pattern": "bebas",
            "food_budget_idr": 60000,
        },
        headers=headers,
    )

    r = client.post(
        "/v1/menus", json={"day": "2026-12-29", "city": "Jakarta"}, headers=headers
    )
    assert r.status_code == 201, r.text
    body = r.json()
    assert len(body["meals"]) == 3
    all_ids = {it["food_id"] for m in body["meals"] for it in m["items"]}
    assert "udang_rebus" not in all_ids
    assert "lauk_misteri" not in all_ids

    with psycopg.connect(fresh_db.dsn, autocommit=True) as conn:
        assert conn.execute("select count(*) from meal_plans").fetchone()[0] == 1
        assert conn.execute("select count(*) from meal_plan_items").fetchone()[0] >= 9

    # FR-209: allergy 'lainnya' disables menu suggestions
    client.put(
        "/v1/profile",
        json={
            "sex_bmr": "wanita", "height_cm": 160, "weight_kg": 70.0,
            "work_activity": "duduk", "recently_active": True, "experience_months": 0,
            "goal": "turun_lemak", "training_days": [1, 3, 5, 6], "session_minutes": 60,
            "equipment": ["dumbbell"], "injuries": [],
            "allergies": ["lainnya"], "diet_pattern": "bebas",
            "food_budget_idr": 60000,
        },
        headers=headers,
    )
    disabled = client.post(
        "/v1/menus", json={"day": "2026-12-29", "city": "Jakarta"}, headers=headers
    )
    assert disabled.status_code == 422, disabled.text
    assert disabled.json()["error"]["code"] == "NO_FEASIBLE_PLAN"

    # FR-214: tanpa_target and tersembunyi are blocked with 403 STATUS_BLOCKED
    for q_flag in ("q1", "q7"):
        answers = {q: "tidak" for q in QUESTIONS}
        answers[q_flag] = "ya"
        client.post("/v1/screenings", json={"answers": answers}, headers=headers)
        blocked = client.post(
            "/v1/menus", json={"day": "2026-12-29", "city": "Jakarta"}, headers=headers
        )
        assert blocked.status_code == 403, f"{q_flag}: {blocked.text}"
        assert blocked.json()["error"]["code"] == "STATUS_BLOCKED"


def test_migration_0005_enforces_diet_pattern_and_timestamps(fresh_db):
    user_id = uuid.uuid4()
    with psycopg.connect(fresh_db.dsn, autocommit=True) as conn:
        conn.execute(
            "insert into users (id, birth_date) values (%s, '1999-01-01')", (user_id,)
        )
        with pytest.raises(psycopg.errors.CheckViolation):
            conn.execute(
                "insert into profiles ("
                "user_id, work_activity, recently_active, experience_months, goal, "
                "training_days, session_minutes, equipment, diet_pattern"
                ") values (%s, 'duduk', true, 0, 'naik_otot', '{1,3}', 60, '{}', 'keto')",
                (user_id,),
            )
        cols = {
            (r[0], r[1])
            for r in conn.execute(
                "select table_name, column_name from information_schema.columns "
                "where table_name in ('nutrition_targets', 'meal_plans') "
                "and column_name = 'created_at'"
            ).fetchall()
        }
        assert cols == {("nutrition_targets", "created_at"), ("meal_plans", "created_at")}
