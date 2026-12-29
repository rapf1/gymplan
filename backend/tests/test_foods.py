"""T-041: foods catalog, allergen safety, import gate, and stale price labels (FR-208..FR-210).

Note: tests use synthetic rows only — real TKPI data requires written permission (DEP-003).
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


@pytest.fixture(autouse=True)
def _pin_clock(monkeypatch):
    from app.domain import rescreening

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


def _sample_food(**over) -> dict[str, object]:
    row: dict[str, object] = {
        "id": "nasi_putih",
        "name_id": "Nasi Putih",
        "role": "pokok",
        "portion_g": 150.0,
        "portion_label": "1 porsi",
        "kcal": 195.0,
        "protein_g": 3.5,
        "fat_g": 0.4,
        "carb_g": 42.0,
        "allergens": [],
        "diet_tags": ["vegetarian", "vegan"],
        "source": "synthetic-test-only",
        "license_note": "synthetic fixture, bukan data TKPI",
    }
    row.update(over)
    return row


def test_import_rejects_rows_missing_source_or_license_note(fresh_db):
    from app.domain.foods import import_foods

    good = _sample_food()
    no_source = _sample_food(id="bad_source", source="   ")
    no_license = _sample_food(id="bad_license", license_note="")

    with psycopg.connect(fresh_db.dsn, autocommit=True) as conn:
        result = import_foods(conn, [good, no_source, no_license])
        assert result["inserted"] == 1
        assert len(result["rejected"]) == 2
        ids = [r[0] for r in conn.execute("select id from foods").fetchall()]
        assert ids == ["nasi_putih"]


def test_fr_209_null_allergens_preserved_as_unknown_and_excluded_when_user_allergic():
    from app.domain.foods import is_food_safe_for_user, menu_disabled_by_allergy

    # Unknown allergens (NULL) are safe ONLY when user has no allergies.
    assert is_food_safe_for_user(None, ["vegan"], diet_pattern="bebas", user_allergies=[]) is True
    assert is_food_safe_for_user(
        None, ["vegan"], diet_pattern="bebas", user_allergies=["tidak ada"]
    ) is True
    # Any real allergy excludes NULL ('tidak diketahui') AND matching allergens.
    assert is_food_safe_for_user(
        None, ["vegan"], diet_pattern="bebas", user_allergies=["udang dan kerang"]
    ) is False
    assert is_food_safe_for_user(
        ["tidak diketahui"], ["vegan"], diet_pattern="bebas", user_allergies=["udang dan kerang"]
    ) is False
    assert is_food_safe_for_user(
        ["udang dan kerang"], ["bebas"], diet_pattern="bebas", user_allergies=["udang dan kerang"]
    ) is False
    assert is_food_safe_for_user(
        ["telur"], ["vegetarian"], diet_pattern="vegetarian", user_allergies=["udang dan kerang"]
    ) is True
    # Diet pattern filtering
    assert is_food_safe_for_user(
        [], ["vegetarian"], diet_pattern="vegan", user_allergies=[]
    ) is False
    assert menu_disabled_by_allergy(["lainnya"]) is True
    assert menu_disabled_by_allergy(["udang dan kerang"]) is False


def test_fr_210_stale_price_over_90_days_is_labeled_in_api(fresh_db):
    from app.domain.foods import import_foods

    with psycopg.connect(fresh_db.dsn, autocommit=True) as conn:
        import_foods(
            conn,
            [
                _sample_food(
                    id="tempe_goreng", name_id="Tempe", role="lauk", allergens=["kedelai"]
                ),
                _sample_food(id="udang_rebus", name_id="Udang", role="lauk", allergens=None),
            ],
        )
        conn.execute(
            "insert into food_prices (food_id, city, price_idr, surveyed_on) values "
            "('tempe_goreng', 'Jakarta', 5000, '2026-09-29'), "  # 91 days old -> stale
            "('udang_rebus', 'Jakarta', 15000, '2026-09-30')"   # 90 days old -> fresh
        )

    client = _client(fresh_db.dsn)
    r = client.get("/v1/foods?city=Jakarta", headers=_auth(uuid.uuid4()))
    assert r.status_code == 200, r.text
    by_id = {item["id"]: item for item in r.json()["items"]}
    assert by_id["tempe_goreng"]["price_label"] == "harga lama"
    assert by_id["udang_rebus"]["price_label"] is None
    assert by_id["udang_rebus"]["allergens"] is None
    assert by_id["udang_rebus"]["allergen_label"] == "tidak diketahui"
