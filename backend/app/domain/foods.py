"""Food catalog, allergen safety, import gate, and price freshness rules (FR-208..FR-210).

Important safety rule: ``allergens = None`` means **"tidak diketahui"** (unknown),
never "allergen-free". Any user with a real allergy must never be served foods
with ``allergens is None`` or overlapping allergens (FR-209).
"""

from __future__ import annotations

import datetime as dt
import math
from typing import Any

ALLOWED_ROLES = frozenset({"pokok", "lauk", "sayur", "camilan"})
ALLOWED_DIET_PATTERNS = frozenset({"bebas", "vegetarian", "vegan"})
STALE_PRICE_DAYS = 90  # FR-210


def _non_empty_text(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    cleaned = value.strip()
    return cleaned or None


def _non_negative_number(value: Any, *, allow_zero: bool = True) -> float | None:
    if isinstance(value, bool):
        return None
    try:
        num = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(num):
        return None
    if num < 0 or (not allow_zero and num == 0):
        return None
    return num


def validate_food_record(record: dict[str, Any]) -> tuple[dict[str, Any] | None, str | None]:
    """Validate one food record before import (FR-208, DEP-003).

    Rejects missing ``source`` or ``license_note`` outright so unlicensed data
    (e.g. TKPI without written permission) can never enter the catalog.
    """
    food_id = _non_empty_text(record.get("id"))
    if not food_id:
        return None, "id kosong"
    name_id = _non_empty_text(record.get("name_id"))
    if not name_id:
        return None, "name_id kosong"
    role = _non_empty_text(record.get("role"))
    if role not in ALLOWED_ROLES:
        return None, "role tidak sah"
    portion_label = _non_empty_text(record.get("portion_label"))
    if not portion_label:
        return None, "portion_label kosong"
    source = _non_empty_text(record.get("source"))
    if not source:
        return None, "source wajib diisi"
    license_note = _non_empty_text(record.get("license_note"))
    if not license_note:
        return None, "license_note wajib diisi"

    portion_g = _non_negative_number(record.get("portion_g"), allow_zero=False)
    kcal = _non_negative_number(record.get("kcal"))
    protein_g = _non_negative_number(record.get("protein_g"))
    fat_g = _non_negative_number(record.get("fat_g"))
    carb_g = _non_negative_number(record.get("carb_g"))
    if None in (portion_g, kcal, protein_g, fat_g, carb_g):
        return None, "nilai porsi atau gizi tidak sah"

    raw_allergens = record.get("allergens")
    if raw_allergens is None:
        # Preserve NULL strictly as unknown ("tidak diketahui"), never coerce to [].
        allergens: list[str] | None = None
    elif isinstance(raw_allergens, list) and all(isinstance(a, str) for a in raw_allergens):
        allergens = [a.strip().lower() for a in raw_allergens if a.strip()]
    else:
        return None, "allergens harus list string atau null"

    raw_tags = record.get("diet_tags", [])
    if not isinstance(raw_tags, list) or not all(isinstance(t, str) for t in raw_tags):
        return None, "diet_tags harus list string"
    diet_tags = [t.strip().lower() for t in raw_tags if t.strip()]

    return {
        "id": food_id,
        "name_id": name_id,
        "role": role,
        "portion_g": portion_g,
        "portion_label": portion_label,
        "kcal": kcal,
        "protein_g": protein_g,
        "fat_g": fat_g,
        "carb_g": carb_g,
        "allergens": allergens,
        "diet_tags": diet_tags,
        "source": source,
        "license_note": license_note,
    }, None


def import_foods(conn, records: list[dict[str, Any]]) -> dict[str, Any]:
    """Validate and upsert food rows; invalid rows are rejected and reported."""
    inserted = 0
    rejected: list[dict[str, Any]] = []
    for index, record in enumerate(records):
        clean, err = validate_food_record(record)
        if err is not None or clean is None:
            rejected.append({"index": index, "id": record.get("id"), "reason": err})
            continue
        conn.execute(
            "insert into foods ("
            "id, name_id, role, portion_g, portion_label, kcal, protein_g, "
            "fat_g, carb_g, allergens, diet_tags, source, license_note"
            ") values (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) "
            "on conflict (id) do update set "
            "name_id = excluded.name_id, role = excluded.role, "
            "portion_g = excluded.portion_g, portion_label = excluded.portion_label, "
            "kcal = excluded.kcal, protein_g = excluded.protein_g, "
            "fat_g = excluded.fat_g, carb_g = excluded.carb_g, "
            "allergens = excluded.allergens, diet_tags = excluded.diet_tags, "
            "source = excluded.source, license_note = excluded.license_note",
            (
                clean["id"], clean["name_id"], clean["role"], clean["portion_g"],
                clean["portion_label"], clean["kcal"], clean["protein_g"],
                clean["fat_g"], clean["carb_g"], clean["allergens"],
                clean["diet_tags"], clean["source"], clean["license_note"],
            ),
        )
        inserted += 1
    return {"inserted": inserted, "rejected": rejected}


def normalise_user_allergies(user_allergies: list[str] | tuple[str, ...]) -> set[str]:
    return {
        a.strip().lower()
        for a in user_allergies
        if a and a.strip().lower() != "tidak ada"
    }


def menu_disabled_by_allergy(user_allergies: list[str] | tuple[str, ...]) -> bool:
    """FR-209: allergy 'lainnya' turns off automated menu suggestions."""
    return "lainnya" in normalise_user_allergies(user_allergies)


def is_food_safe_for_user(
    allergens: list[str] | None,
    diet_tags: list[str],
    *,
    diet_pattern: str,
    user_allergies: list[str] | tuple[str, ...],
) -> bool:
    """FR-209 + diet pattern filter.

    Unknown allergens (``None``) are excluded whenever the user declares any
    allergy other than ``"tidak ada"``.
    """
    active_allergies = normalise_user_allergies(user_allergies)
    if "lainnya" in active_allergies:
        return False
    if active_allergies:
        if allergens is None:
            return False
        food_allergens = {a.strip().lower() for a in allergens}
        if "tidak diketahui" in food_allergens:
            return False
        if food_allergens & active_allergies:
            return False

    tags = {t.strip().lower() for t in diet_tags}
    if diet_pattern == "vegan" and "vegan" not in tags:
        return False
    if diet_pattern == "vegetarian" and not ({"vegetarian", "vegan"} & tags):
        return False
    return True


def price_label(surveyed_on: dt.date | None, today: dt.date) -> str | None:
    """FR-210: prices older than 90 days carry the label 'harga lama'."""
    if surveyed_on is None:
        return None
    if (today - surveyed_on).days > STALE_PRICE_DAYS:
        return "harga lama"
    return None
