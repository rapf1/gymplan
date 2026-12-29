"""Reviewed exercise catalog endpoint (API-08, FR-004, TC-004)."""

from __future__ import annotations

from fastapi import APIRouter, Query, Request

from app.api.consents import CurrentUser, database_url
from app.db.session import user_transaction
from app.domain.exercises import canonical_muscle, safe_media_url
from app.errors import INVALID_FIELD, ApiError

router = APIRouter()

ALLOWED_LEVELS = frozenset({"pemula", "menengah"})
DEFAULT_LIMIT = 50
MAX_LIMIT = 100


def _serialise(row) -> dict[str, object]:
    media = safe_media_url(row[9], row[10])
    return {
        "id": row[0],
        "name_id": row[1],
        "instructions_id": row[2],
        "pattern": row[3],
        "primary_muscle": row[4],
        "secondary_muscles": list(row[5]),
        "equipment": row[6],
        "level": row[7],
        "excluded_areas": list(row[8]),
        "media_url": media,
        "media_license": row[10] if media else None,
        "source": row[11],
        "reviewed_at": row[12].isoformat(),
    }


@router.get("/exercises")
def list_exercises(
    user_id: CurrentUser,
    request: Request,
    muscle: str | None = Query(default=None, max_length=64),
    equipment: str | None = Query(default=None, max_length=64),
    level: str | None = Query(default=None, max_length=32),
    limit: int = Query(default=DEFAULT_LIMIT, ge=1, le=MAX_LIMIT),
    offset: int = Query(default=0, ge=0),
) -> dict[str, object]:
    """API-08: return only human-reviewed exercises (reviewed_at IS NOT NULL)."""
    if level is not None and level not in ALLOWED_LEVELS:
        raise ApiError(
            400, INVALID_FIELD, "Level harus pemula atau menengah.", "level"
        )

    clauses = ["reviewed_at is not null"]
    params: list[object] = []

    if muscle is not None:
        clauses.append("primary_muscle = %s")
        params.append(canonical_muscle(muscle))
    if equipment is not None:
        clauses.append("lower(equipment) = %s")
        params.append(equipment.strip().lower())
    if level is not None:
        clauses.append("level = %s")
        params.append(level)

    where = " and ".join(clauses)
    with user_transaction(database_url(request), user_id) as conn:
        total = conn.execute(
            f"select count(*) from exercises where {where}",  # noqa: S608
            tuple(params),
        ).fetchone()[0]
        rows = conn.execute(
            f"select id, name_id, instructions_id, pattern, primary_muscle, "  # noqa: S608
            f"secondary_muscles, equipment, level, excluded_areas, media_url, "
            f"media_license, source, reviewed_at "
            f"from exercises where {where} "
            f"order by lower(name_id), id "
            f"limit %s offset %s",
            (*params, limit, offset),
        ).fetchall()

    return {
        "items": [_serialise(row) for row in rows],
        "pagination": {
            "limit": limit,
            "offset": offset,
            "total": total,
        },
    }
