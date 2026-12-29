"""Foods catalog endpoint (FR-208..FR-210)."""

from __future__ import annotations

from fastapi import APIRouter, Query, Request

from app.api.consents import CurrentUser, database_url
from app.db.session import user_transaction
from app.domain import rescreening
from app.domain.foods import ALLOWED_ROLES, price_label
from app.errors import INVALID_FIELD, ApiError

router = APIRouter()

DEFAULT_LIMIT = 50
MAX_LIMIT = 100


@router.get("/foods")
def list_foods(
    user_id: CurrentUser,
    request: Request,
    role: str | None = Query(default=None, max_length=32),
    city: str | None = Query(default=None, max_length=64),
    limit: int = Query(default=DEFAULT_LIMIT, ge=1, le=MAX_LIMIT),
    offset: int = Query(default=0, ge=0),
) -> dict[str, object]:
    """Return foods with optional latest city price and FR-210 stale price label."""
    if role is not None and role not in ALLOWED_ROLES:
        raise ApiError(
            400, INVALID_FIELD, "Role makanan harus pokok, lauk, sayur, atau camilan.", "role"
        )

    today = rescreening.today_utc()
    clauses: list[str] = []
    where_params: list[object] = []
    if role is not None:
        clauses.append("f.role = %s")
        where_params.append(role)
    where_sql = f"where {' and '.join(clauses)}" if clauses else ""

    with user_transaction(database_url(request), user_id) as conn:
        total = conn.execute(
            f"select count(*) from foods f {where_sql}",  # noqa: S608
            tuple(where_params),
        ).fetchone()[0]

        if city is not None:
            city_clean = city.strip()
            rows = conn.execute(
                f"select f.id, f.name_id, f.role, f.portion_g, f.portion_label, "  # noqa: S608
                f"       f.kcal, f.protein_g, f.fat_g, f.carb_g, f.allergens, "
                f"       f.diet_tags, f.source, f.license_note, "
                f"       p.price_idr, p.surveyed_on "
                f"from foods f "
                f"left join lateral ("
                f"  select price_idr, surveyed_on from food_prices "
                f"  where food_id = f.id and lower(city) = lower(%s) "
                f"  order by surveyed_on desc limit 1"
                f") p on true "
                f"{where_sql} "
                f"order by lower(f.name_id), f.id "
                f"limit %s offset %s",
                (city_clean, *where_params, limit, offset),
            ).fetchall()
        else:
            rows = conn.execute(
                f"select f.id, f.name_id, f.role, f.portion_g, f.portion_label, "  # noqa: S608
                f"       f.kcal, f.protein_g, f.fat_g, f.carb_g, f.allergens, "
                f"       f.diet_tags, f.source, f.license_note, "
                f"       null::int, null::date "
                f"from foods f "
                f"{where_sql} "
                f"order by lower(f.name_id), f.id "
                f"limit %s offset %s",
                (*where_params, limit, offset),
            ).fetchall()

    items = []
    for r in rows:
        allergens = list(r[9]) if r[9] is not None else None
        surveyed_on = r[14]
        items.append({
            "id": r[0],
            "name_id": r[1],
            "role": r[2],
            "portion_g": float(r[3]),
            "portion_label": r[4],
            "kcal": float(r[5]),
            "protein_g": float(r[6]),
            "fat_g": float(r[7]),
            "carb_g": float(r[8]),
            "allergens": allergens,
            "allergen_label": "tidak diketahui" if allergens is None else None,
            "diet_tags": list(r[10]),
            "source": r[11],
            "license_note": r[12],
            "price_idr": r[13],
            "price_surveyed_on": surveyed_on.isoformat() if surveyed_on else None,
            "price_label": price_label(surveyed_on, today),
        })

    return {
        "items": items,
        "pagination": {"limit": limit, "offset": offset, "total": total},
    }
