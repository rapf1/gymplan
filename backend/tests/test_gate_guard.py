"""The boot guard for health routes must actually fire (gates.assert_health_routes).

The first version of gates.py mentioned this guard in its docstring without
implementing it, and two health routes shipped ungated. The second version
detected routes but could pass vacuously when detection went blind. These tests
pin both properties, and the probe apps lower the detection floor explicitly so
the floor itself stays tested on the real app.
"""

from __future__ import annotations

import secrets

import pytest
from fastapi import Depends, FastAPI

from app.api import gates
from app.api.gates import (
    GATE_EXEMPT,
    MIN_DETECTED_HEALTH_ROUTES,
    assert_health_routes,
    health_data_gate,
)
from app.config import Settings
from app.main import _iter_api_routes, create_app

# Probe apps below contain a single route, so they opt out of the production
# floor on purpose; test_real_app_passes_the_guard is what enforces the floor.
PROBE = {"min_detected": 0}


def _settings():
    return Settings(auth_keys={"k": secrets.token_bytes(32)}, auth_algorithms=["HS256"])


def test_real_app_passes_the_guard_with_the_production_floor():
    """The shipped app must satisfy its own guard AND detect enough routes."""
    app = create_app(settings=_settings())
    assert_health_routes(app)  # floor defaults to production
    assert MIN_DETECTED_HEALTH_ROUTES > 1


def test_ungated_health_route_is_rejected():
    """A new route that reads a health table without the gate fails the boot."""
    probe = FastAPI()

    @probe.get("/v1/forgotten")
    def forgotten() -> dict[str, bool]:
        # Mentions a health table, so the guard must demand a gate.
        return {"ok": bool("select * from body_metrics")}

    with pytest.raises(RuntimeError, match="tanpa gerbang"):
        assert_health_routes(probe, **PROBE)


def test_gated_health_route_is_accepted():
    probe = FastAPI()

    @probe.get("/v1/ok")
    def ok(_gate: None = Depends(health_data_gate)) -> dict[str, bool]:  # noqa: B008
        return {"ok": bool("select * from screenings")}

    assert_health_routes(probe, **PROBE)


def test_route_without_health_tables_is_not_demanded_a_gate():
    probe = FastAPI()

    @probe.get("/v1/harmless")
    def harmless() -> dict[str, bool]:
        return {"ok": True}

    assert_health_routes(probe, **PROBE)


def test_blind_detection_fails_instead_of_checking_nothing(monkeypatch):
    """If detection goes blind, the boot must fail -- not silently check nothing.

    A refactor that moves queries into constants (or builds table names at
    runtime) would make every route report "not health data". Without a floor
    the guard would then pass while inspecting nothing, which is the failure
    mode that let ungated routes ship originally.
    """
    probe = FastAPI()

    @probe.get("/v1/profile")
    def profile(_gate: None = Depends(health_data_gate)) -> dict[str, bool]:  # noqa: B008
        return {"ok": bool("select * from injuries")}

    assert_health_routes(probe, min_detected=1)  # control: detection sees it

    monkeypatch.setattr(gates, "_touches_health_table", lambda endpoint, **kw: False)
    with pytest.raises(RuntimeError, match="vakum"):
        assert_health_routes(probe, min_detected=1)


def test_real_app_fails_when_detection_goes_blind(monkeypatch):
    """The production floor is what makes a blind detector a loud failure."""
    app = create_app(settings=_settings())
    assert_health_routes(app)

    monkeypatch.setattr(gates, "_touches_health_table", lambda endpoint, **kw: False)
    with pytest.raises(RuntimeError, match="vakum"):
        assert_health_routes(app)


def test_exemptions_are_explicit_and_justified():
    """Every exemption carries a reason, so they cannot be added silently."""
    for key, reason in GATE_EXEMPT.items():
        assert reason and len(reason) > 10, f"{key} tanpa alasan yang jelas"
    # Exemptions are the gate-creating routes, UU PDP statutory rights, and
    # ETH-005 adverse-event reporting.
    assert set(GATE_EXEMPT) == {
        "POST /v1/consents",
        "GET /v1/consents",
        "POST /v1/age-check",
        "DELETE /v1/account",
        "GET /v1/export",
        "POST /v1/research/adverse-events",
    }


def test_guard_detects_a_route_that_lost_its_gate():
    """Dropping Depends from a health route must be caught, not tolerated."""
    probe = FastAPI()

    @probe.get("/v1/profile")
    def profile() -> dict[str, bool]:
        return {"ok": bool("select * from injuries")}

    with pytest.raises(RuntimeError, match="tanpa gerbang"):
        assert_health_routes(probe, **PROBE)


def test_guard_follows_a_query_hidden_in_a_helper():
    """A query moved into a helper must still be detected.

    Matching only the endpoint's own source missed this shape entirely: the
    handler body names no table because the query lives one call away.
    """
    probe = FastAPI()

    def _fetch(conn):
        return conn.execute("select weight_kg from body_metrics")

    @probe.get("/v1/hidden")
    def hidden() -> dict[str, bool]:
        return {"ok": _fetch is not None}

    with pytest.raises(RuntimeError, match="tanpa gerbang"):
        assert_health_routes(probe, **PROBE)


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
        assert_health_routes(probe, **PROBE)


def test_guard_terminates_on_recursive_helpers():
    """A self-referencing helper must not hang the boot."""
    probe = FastAPI()

    def _recursive(n):
        return _recursive(n - 1) if n > 0 else conn.execute("select * from profiles")  # noqa: F821

    @probe.get("/v1/recursive")
    def recursive_route() -> dict[str, bool]:
        return {"ok": _recursive is not None}

    with pytest.raises(RuntimeError, match="tanpa gerbang"):
        assert_health_routes(probe, **PROBE)


def test_real_health_routes_are_actually_detected():
    """Name the routes the guard must see, so a blind detector is caught.

    This is the regression the earlier review found: the guard reported nothing
    for a route that reads users, profiles, body_metrics and screenings through
    helpers, so its gate existed only because it was typed by hand.
    """
    app = create_app(settings=_settings())
    seen = {
        path
        for path, route, _deps in _iter_api_routes(app)
        if gates._touches_health_table(getattr(route, "endpoint", None))
    }
    for expected in (
        "/v1/nutrition/target",
        "/v1/screenings/current",
        "/v1/profile",
        "/v1/corrections/evaluate",
        "/v1/plans/current",
    ):
        assert expected in seen, f"guard tidak mendeteksi {expected}"
