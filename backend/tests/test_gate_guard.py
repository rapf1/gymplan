"""The boot guard for health routes must actually fire (gates.assert_health_routes).

The earlier version of gates.py mentioned this guard in its docstring without
implementing it, and two health routes shipped ungated. These tests pin the
guard's real behaviour, including that it cannot pass vacuously.
"""

from __future__ import annotations

import secrets

import pytest
from fastapi import Depends, FastAPI

from app.api.gates import GATE_EXEMPT, assert_health_routes, health_data_gate
from app.config import Settings
from app.main import create_app


def _settings():
    return Settings(auth_keys={"k": secrets.token_bytes(32)}, auth_algorithms=["HS256"])


def test_real_app_passes_the_guard():
    """The shipped app must satisfy its own guard."""
    assert_health_routes(create_app(settings=_settings()))


def test_ungated_health_route_is_rejected():
    """A new route that reads a health table without the gate fails the boot."""
    probe = FastAPI()

    @probe.get("/v1/forgotten")
    def forgotten() -> dict[str, bool]:
        # Mentions a health table, so the guard must demand a gate.
        return {"ok": bool("select * from body_metrics")}

    with pytest.raises(RuntimeError, match="tanpa gerbang"):
        assert_health_routes(probe)


def test_gated_health_route_is_accepted():
    probe = FastAPI()

    @probe.get("/v1/ok")
    def ok(_gate: None = Depends(health_data_gate)) -> dict[str, bool]:  # noqa: B008
        return {"ok": bool("select * from screenings")}

    assert_health_routes(probe)


def test_route_without_health_tables_is_not_demanded_a_gate():
    probe = FastAPI()

    @probe.get("/v1/harmless")
    def harmless() -> dict[str, bool]:
        return {"ok": True}

    assert_health_routes(probe)


def test_exemptions_are_explicit_and_justified():
    """Every exemption carries a reason, so they cannot be added silently."""
    for key, reason in GATE_EXEMPT.items():
        assert reason and len(reason) > 10, f"{key} tanpa alasan yang jelas"
    # The three exemptions are the gate-creating routes themselves.
    assert set(GATE_EXEMPT) == {
        "POST /v1/consents", "GET /v1/consents", "POST /v1/age-check",
    }


def test_guard_detects_a_route_that_lost_its_gate():
    """Dropping Depends from a real health route must be caught, not tolerated."""
    probe = FastAPI()

    @probe.get("/v1/profile")
    def profile() -> dict[str, bool]:
        return {"ok": bool("select * from injuries")}

    with pytest.raises(RuntimeError, match="tanpa gerbang"):
        assert_health_routes(probe)


def test_guard_follows_a_query_hidden_in_a_helper():
    """A query moved into a helper must still be detected.

    Matching only the endpoint's own source missed this shape entirely: the
    handler body names no table because the query lives one call away. The guard
    now follows module-level helpers reachable from the handler, so this cannot
    quietly become an ungated health route.
    """
    probe = FastAPI()

    def _fetch(conn):
        return conn.execute("select weight_kg from body_metrics")

    @probe.get("/v1/hidden")
    def hidden() -> dict[str, bool]:
        return {"ok": _fetch is not None}

    with pytest.raises(RuntimeError, match="tanpa gerbang"):
        assert_health_routes(probe)


def test_guard_follows_a_helper_two_calls_deep():
    """Transitivity: the chain must be followed, not just one hop."""
    probe = FastAPI()

    def _inner(conn):
        return conn.execute("select * from injuries")

    def _outer(conn):
        return _inner(conn)

    @probe.get("/v1/deep")
    def deep() -> dict[str, bool]:
        return {"ok": _outer is not None}

    with pytest.raises(RuntimeError, match="tanpa gerbang"):
        assert_health_routes(probe)


def test_guard_terminates_on_recursive_helpers():
    """A self-referencing helper must not hang the boot."""
    probe = FastAPI()

    def _recursive(n):
        return _recursive(n - 1) if n > 0 else conn.execute("select * from profiles")  # noqa: F821

    @probe.get("/v1/recursive")
    def recursive_route() -> dict[str, bool]:
        return {"ok": _recursive is not None}

    with pytest.raises(RuntimeError, match="tanpa gerbang"):
        assert_health_routes(probe)
