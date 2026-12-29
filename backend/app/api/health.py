"""Liveness probe (API-21). The only route without authentication (PRD I4).

It deliberately does not touch the database: a health check that queries the
DB turns into a lever for amplifying load and makes "up" mean two different
things. Readiness for the DB belongs in a separate, internal probe.
"""

from __future__ import annotations

from fastapi import APIRouter

router = APIRouter()


@router.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}
