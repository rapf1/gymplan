"""Uniform error envelope (PRD I7).

Every error response is ``{"error": {"code", "message", "field"}}``. All three
keys are always present, ``field`` being null when not applicable, so clients
can depend on one stable shape (Hyrum's Law).
"""

from __future__ import annotations

import logging

from fastapi import Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

logger = logging.getLogger("gymplan.api")

UNAUTHENTICATED = "UNAUTHENTICATED"
INVALID_FIELD = "INVALID_FIELD"
STATUS_BLOCKED = "STATUS_BLOCKED"
CONFIRM_REQUIRED = "CONFIRM_REQUIRED"
NO_FEASIBLE_PLAN = "NO_FEASIBLE_PLAN"
RATE_LIMITED = "RATE_LIMITED"
NOT_FOUND = "NOT_FOUND"
INTERNAL = "INTERNAL"


class ApiError(Exception):
    """Raised anywhere in the request path to produce an I7 response."""

    def __init__(self, status: int, code: str, message: str, field: str | None = None) -> None:
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message
        self.field = field


def error_response(status: int, code: str, message: str, field: str | None = None) -> JSONResponse:
    return JSONResponse(
        status_code=status,
        content={"error": {"code": code, "message": message, "field": field}},
    )


def _first_field(errors: list[dict]) -> str | None:
    """Name the offending top-level input without echoing the submitted value.

    Pydantic points at the deepest element ("equipment.0", or
    "injuries.0.area"), but the client highlights a form field, so the reported
    name is the first level under ``body``. That keeps ``injuries`` and
    ``equipment`` stable no matter how deeply the error sits, and never leaks a
    list index or a nested key.
    """
    for err in errors:
        loc = [part for part in err.get("loc", []) if part != "body"]
        if loc:
            return str(loc[0])
    return None


async def api_error_handler(_request: Request, exc: ApiError) -> JSONResponse:
    return error_response(exc.status, exc.code, exc.message, exc.field)


async def validation_error_handler(_request: Request, exc: RequestValidationError) -> JSONResponse:
    # The PRD only allows 400 INVALID_FIELD for bad input; FastAPI's 422 is
    # reserved for NO_FEASIBLE_PLAN, so translate here.
    return error_response(400, INVALID_FIELD, "Masukan tidak valid.", _first_field(exc.errors()))


async def unhandled_error_handler(request: Request, exc: Exception) -> JSONResponse:
    # Log the type and route only: never the message, which can embed user data.
    logger.error("unhandled error on %s: %s", request.url.path, type(exc).__name__)
    return error_response(500, INTERNAL, "Terjadi kesalahan. Coba lagi.", None)
