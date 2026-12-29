"""FastAPI application factory.

Auth configuration is injected, never defaulted. Starting without it raises,
so a misconfigured deployment fails at boot instead of silently trusting
tokens nobody can verify.
"""

from __future__ import annotations

import logging
import time
import uuid

from fastapi import Depends, FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from app.api import (
    adherence,
    age,
    body_metrics,
    consents,
    corrections,
    exercises,
    foods,
    health,
    logs,
    me,
    menus,
    nutrition,
    plan_items,
    planning,
    plans,
    privacy,
    profile,
    progression,
    research,
    screenings,
    symptoms,
)
from app.api.gates import assert_health_routes
from app.auth.deps import current_user_id
from app.config import Settings, load_settings
from app.errors import (
    ApiError,
    api_error_handler,
    unhandled_error_handler,
    validation_error_handler,
)
from app.rate_limit import RateLimitStore, make_rate_limit_middleware

API_PREFIX = "/v1"

# Dedicated request logger. NFR-017: it records method, path, status and
# duration only -- never query strings, bodies, headers, tokens or emails.
access_logger = logging.getLogger("gymplan.access")


class _EchoBody(BaseModel):
    count: int


def create_app(
    settings: Settings | None = None,
    *,
    rate_limit_store: RateLimitStore | None = None,
) -> FastAPI:
    settings = settings or load_settings()
    _validate_settings(settings)

    app = FastAPI(title="GymPlan API", version="1.0.0", docs_url=None, redoc_url=None)
    app.state.settings = settings

    if settings.api_cors_origin:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=[settings.api_cors_origin],
            allow_credentials=True,
            allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
            allow_headers=["Authorization", "Content-Type"],
        )

    app.add_exception_handler(ApiError, api_error_handler)
    app.add_exception_handler(RequestValidationError, validation_error_handler)
    app.add_exception_handler(Exception, unhandled_error_handler)

    app.middleware("http")(_redacting_access_log)
    # NFR-016: 60 req/min/user limiter. InMemoryRateLimitStore is single-instance;
    # inject a shared RateLimitStore (e.g. Redis) when scaling horizontally.
    app.middleware("http")(
        make_rate_limit_middleware(
            store=rate_limit_store,
            limit_per_minute=settings.rate_limit_per_minute,
        )
    )

    app.include_router(health.router, prefix=API_PREFIX)
    app.include_router(me.router, prefix=API_PREFIX)
    app.include_router(adherence.router, prefix=API_PREFIX)
    app.include_router(menus.router, prefix=API_PREFIX)
    app.include_router(consents.router, prefix=API_PREFIX)
    app.include_router(age.router, prefix=API_PREFIX)
    app.include_router(body_metrics.router, prefix=API_PREFIX)
    app.include_router(screenings.router, prefix=API_PREFIX)
    app.include_router(symptoms.router, prefix=API_PREFIX)
    app.include_router(profile.router, prefix=API_PREFIX)
    app.include_router(nutrition.router, prefix=API_PREFIX)
    app.include_router(plans.router, prefix=API_PREFIX)
    app.include_router(privacy.router, prefix=API_PREFIX)
    app.include_router(plan_items.router, prefix=API_PREFIX)
    app.include_router(progression.router, prefix=API_PREFIX)
    app.include_router(research.router, prefix=API_PREFIX)
    app.include_router(planning.router, prefix=API_PREFIX)
    app.include_router(corrections.router, prefix=API_PREFIX)
    app.include_router(exercises.router, prefix=API_PREFIX)
    app.include_router(foods.router, prefix=API_PREFIX)
    app.include_router(logs.router, prefix=API_PREFIX)
    if settings.enable_diagnostics:
        _register_diagnostic_routes(app)
    _assert_all_routes_authenticated(app)
    assert_health_routes(app)
    return app


async def _redacting_access_log(request: Request, call_next):
    """Record one line per request with no sensitive material (NFR-017)."""
    started = time.perf_counter()
    response = await call_next(request)
    duration_ms = (time.perf_counter() - started) * 1000
    access_logger.info(
        "%s %s -> %s (%.1f ms)",
        request.method,
        request.url.path,  # path only: the query string may carry identifiers
        response.status_code,
        duration_ms,
    )
    return response


def _validate_settings(settings: Settings) -> None:
    if not settings.auth_keys or not settings.auth_algorithms:
        raise RuntimeError(
            "Autentikasi belum dikonfigurasi: AUTH_JWKS/AUTH_SECRET dan "
            "AUTH_ALGORITHMS wajib diisi. Menolak start daripada menerima "
            "token yang tidak bisa diverifikasi."
        )
    if "none" in [a.lower() for a in settings.auth_algorithms]:
        raise RuntimeError("Algoritma 'none' tidak boleh diaktifkan.")
    if settings.api_cors_origin == "*":
        raise RuntimeError(
            "API_CORS_ORIGIN '*' tidak boleh dipakai bersama allow_credentials=True."
        )


def _register_diagnostic_routes(app: FastAPI) -> None:
    """Routes that exist so the error envelope can be exercised end to end.

    ``_echo`` proves body validation maps to 400 INVALID_FIELD (not FastAPI's
    default 422); ``_boom`` proves 500 responses leak nothing.

    Both MUST authenticate. Declaring the dependency is not enough on its own:
    ``_assert_all_routes_authenticated`` below fails the boot if any /v1 route
    other than /health forgets it, so this cannot silently regress.
    """
    # Explicit Depends() rather than Annotated[...]: inside a nested function the
    # postponed annotations cannot resolve, and the dependency silently vanishes.
    # ruff B008 is disabled for these lines only, and a test asserts the routes
    # actually authenticate.
    @app.post(f"{API_PREFIX}/_echo")
    def echo(body: _EchoBody, _user: uuid.UUID = Depends(current_user_id)) -> dict[str, int]:  # noqa: B008
        return {"count": body.count}

    @app.get(f"{API_PREFIX}/_boom")
    def boom(_user: uuid.UUID = Depends(current_user_id)) -> None:  # noqa: B008
        raise RuntimeError("simulasi kegagalan internal yang rahasia")

    @app.post(f"{API_PREFIX}/_whoami")
    def whoami(
        request: Request,
        user_id: uuid.UUID = Depends(current_user_id),  # noqa: B008
    ) -> dict[str, str]:
        # Deliberately ignores any user_id the caller tried to supply.
        return {"user_id": str(user_id), "path": request.url.path}

    @app.post(f"{API_PREFIX}/_screening_probe")
    def screening_probe(
        _gate: None = Depends(consents.health_gate),  # noqa: B008
    ) -> dict[str, bool]:
        """Stand-in for POST /v1/screenings until T-013 builds the real one.

        It exists only so the FR-001 gate can be exercised end to end; it
        deliberately stores nothing. T-013 must reuse the same dependency.
        """
        return {"would_ask_health_questions": True}


PUBLIC_ROUTES = {f"{API_PREFIX}/health"}  # API-21: the only unauthenticated route


_AUTH_DEPENDENCY = "current_user_id"


def _collect_dependency_names(dependant) -> set[str]:
    """Walk the dependant tree, including sub-dependencies.

    ``Annotated[..., Depends(f)]`` parameters show up as sub-dependencies, while
    ``x = Depends(f)`` shows up in ``.dependencies`` -- both matter.
    """
    names: set[str] = set()

    def walk(node) -> None:
        if node is None:
            return
        for dep in getattr(node, "dependencies", []) or []:
            call = getattr(dep, "call", None)
            if call is not None:
                names.add(getattr(call, "__name__", str(call)))
            walk(dep)
        for sub in getattr(node, "sub_dependencies", []) or []:
            call = getattr(sub, "call", None)
            if call is not None:
                names.add(getattr(call, "__name__", str(call)))
            walk(sub)

    walk(dependant)
    return names


def _iter_api_routes(app_or_router, prefix: str = "", inherited_deps: tuple = ()):
    """Yield ``(effective_path, route, router_dependencies)`` for every route.

    Newer FastAPI keeps included routers as ``_IncludedRouter`` nodes rather
    than flattening them. Their child routes carry *unprefixed* paths ("/me")
    and the include prefix lives in ``include_context.prefix``, so both must be
    threaded through descent -- otherwise module-defined routes are invisible
    and the guard passes vacuously.
    """
    router_deps = inherited_deps + tuple(getattr(app_or_router, "dependencies", ()) or ())
    for route in getattr(app_or_router, "routes", []):
        path = prefix + getattr(route, "path", "")
        nested = getattr(route, "original_router", None)
        if nested is None:
            yield path, route, router_deps
            continue
        ctx = getattr(route, "include_context", None)
        sub_prefix = getattr(ctx, "prefix", "") or ""
        # Router-level dependencies also protect the routes inside it.
        ctx_deps = tuple(getattr(ctx, "dependencies", ()) or ())
        yield from _iter_api_routes(
            nested,
            path + sub_prefix,
            router_deps + tuple(getattr(d, "dependency", d) for d in ctx_deps),
        )


def _assert_all_routes_authenticated(app: FastAPI) -> None:
    """Fail at boot if any /v1 route other than /health lacks authentication.

    PRD I4 is a closed-world rule: new routes must opt out explicitly, and the
    only allowed opt-out is /v1/health.
    """
    unprotected = []
    seen = 0
    for path, route, router_deps in _iter_api_routes(app):
        if not path.startswith(API_PREFIX) or path in PUBLIC_ROUTES:
            continue
        if not (getattr(route, "methods", set()) or set()):
            continue
        seen += 1
        names = _collect_dependency_names(getattr(route, "dependant", None))
        names |= {getattr(d, "__name__", str(d)) for d in router_deps}
        if _AUTH_DEPENDENCY not in names:
            unprotected.append(path)
    if seen == 0:
        # Never let the guard pass because it found nothing to check.
        raise RuntimeError("Tidak ada route /v1 yang diperiksa; guard autentikasi rusak")
    if unprotected:
        raise RuntimeError(f"Route /v1 tanpa autentikasi: {sorted(unprotected)}")
