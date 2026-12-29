"""Health-data gates shared by every route that touches health data.

PRD F1 puts safety first, so a route that reads or writes health data must pass
both gates before it reaches the database:

* FR-001 -- the two health consents are active (``health_gate``).
* SAFE-001 -- the age check ran, which is the only thing that can create the
  ``users`` row and therefore the only place a birth date is stored.

Declaring the dependency is not enough on its own: ``assert_health_routes`` (in
this module) fails at boot if a /v1 route touching health tables forgets it, and
it also fails if detection goes blind rather than passing over an empty set.
"""

from __future__ import annotations

import inspect
import uuid

from fastapi import Request

from app.api.consents import CurrentUser, database_url
from app.api.consents import health_gate as _consent_gate
from app.db.session import user_transaction
from app.domain import rescreening
from app.domain.age import is_eligible
from app.errors import STATUS_BLOCKED, ApiError


def age_gate(request: Request, user_id: CurrentUser) -> None:
    """SAFE-001 & PRD F7: require validated age inside 19-60 on health routes.

    A ``users`` row exists as soon as the first consent is recorded (PRD B puts
    consent first), so the presence of a row proves nothing. The check verifies
    a stored birth date AND that the user is still inside 19-60 (PRD F7: users
    aging past 60 lose plans/targets while export remains available).
    """
    with user_transaction(database_url(request), user_id) as conn:
        row = conn.execute(
            "select birth_date from users where id = %s", (user_id,)
        ).fetchone()
    if row is None or row[0] is None:
        raise ApiError(
            403,
            STATUS_BLOCKED,
            "Cek usia belum dilakukan. Selesaikan pendaftaran dulu.",
            None,
        )
    if not is_eligible(row[0], rescreening.today_utc()):
        raise ApiError(
            403,
            STATUS_BLOCKED,
            "Usia di luar rentang 19-60 tahun. Rencana dihentikan; data tetap dapat diekspor.",
            None,
        )


def health_data_gate(request: Request, user_id: CurrentUser) -> None:
    """Both gates, in safety order: age first, then consent."""
    age_gate(request, user_id)
    _consent_gate(request, user_id)


def _route_dependency_names(route) -> set[str]:
    """All dependency function names reachable from a route, recursively."""
    names: set[str] = set()

    def walk(node) -> None:
        if node is None:
            return
        for dep in (getattr(node, "dependencies", None) or []):
            call = getattr(dep, "call", None)
            if call is not None:
                names.add(getattr(call, "__name__", str(call)))
            walk(dep)
        for sub in (getattr(node, "sub_dependencies", None) or []):
            call = getattr(sub, "call", None)
            if call is not None:
                names.add(getattr(call, "__name__", str(call)))
            walk(sub)

    walk(route)
    return names


# Health tables live in one place so the guard and the docs cannot drift.
HEALTH_TABLES = (
    "screenings", "clearances", "profiles", "injuries", "body_metrics",
    "plans", "plan_sessions", "plan_items",
    "workout_sessions", "workout_logs", "nutrition_targets", "meal_plans",
    "adherence_reports", "adverse_events", "symptom_reports",
)

# `users` is deliberately NOT in the list above. Its only health column is
# birth_date, but the table name also appears in handlers that merely echo
# onboarding state (e.g. planning/initial-rir), so matching the bare word would
# produce false positives and force gates on routes that read no health data.
# Routes that read users.birth_date cite it explicitly below.
BIRTH_DATE_MARKERS = ("birth_date",)

# Routes that legitimately touch a health table without a gate, with the reason.
# Everything else is detected automatically, so a new health route cannot be
# forgotten -- that is exactly how GET /v1/profile slipped through when this was
# a hand-maintained list.
GATE_EXEMPT = {
    # Consent is the gate for itself, and it must work before the age check
    # (PRD B ordering), so requiring health_data_gate here would deadlock
    # onboarding.
    "POST /v1/consents": "gerbang persetujuan itu sendiri; PRD B menaruhnya paling awal",
    # The consent record is the user's own legal evidence, not health data.
    "GET /v1/consents": "catatan persetujuan milik pengguna, bukan data kesehatan",
    # The age check is the thing that creates users.birth_date; requiring the
    # age gate on it would be circular.
    "POST /v1/age-check": "cek usia adalah gerbangnya sendiri",
    # Statutory erasure right (UU PDP / FR-013): must stay reachable even
    # after consent withdrawal or without an active age check.
    "DELETE /v1/account": (
        "hak hapus akun UU PDP (FR-013) tetap harus bisa dijalankan tanpa konsen aktif"
    ),
    # Statutory access/portability right (UU PDP / FR-014): RLS restricts every
    # table to the verified JWT owner even when consent has been withdrawn.
    "GET /v1/export": "hak ekspor data UU PDP (FR-014) dibatasi RLS ke pemilik token",
    # Ethics safety rule (ETH-005): participants must always be able to report
    # adverse events even after withdrawing consent or aging past 60.
    "POST /v1/research/adverse-events": (
        "laporan kejadian merugikan keselamatan peserta (ETH-005) wajib selalu terbuka"
    ),
}

GATE_NAMES = frozenset({"health_data_gate", "health_gate", "age_gate"})

# The real app has well over this many health routes. Requiring a floor means a
# broken detector fails the boot instead of silently checking nothing.
MIN_DETECTED_HEALTH_ROUTES = 3


def _called_names(source: str) -> set[str]:
    """Names of the functions a handler calls, so helpers can be followed.

    ``inspect.getsource`` returns a *nested* handler's source with its original
    indentation, which makes ``ast.parse`` raise IndentationError -- and that was
    silently swallowed, so a decorated route defined inside a factory or a test
    reported no calls at all. Dedenting first is what makes the walk work for
    both module-level and nested handlers.
    """
    import ast
    import textwrap

    try:
        tree = ast.parse(textwrap.dedent(source))
    except SyntaxError:
        return set()
    names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
            names.add(node.func.id)
        elif isinstance(node, ast.Name):
            # Handing a helper around as a value also reaches it.
            names.add(node.id)
    return names


def _resolve_helper(endpoint, module, name: str):
    """Find the function a handler calls, including a closure it captured.

    Route handlers in tests (and real routers nested in a factory) capture their
    helpers as closures instead of module attributes, so the module namespace
    alone is not enough.
    """
    helper = getattr(module, name, None) if module is not None else None
    if inspect.isfunction(helper):
        return helper
    for cell in getattr(endpoint, "__closure__", None) or ():
        try:
            candidate = cell.cell_contents
        except ValueError:  # empty cell
            continue
        if inspect.isfunction(candidate) and candidate.__name__ == name:
            return candidate
    return None


def _source_names_health_table(source: str) -> bool:
    import re

    patterns = [rf"\b{table}\b" for table in HEALTH_TABLES]
    patterns += [rf"\b{marker}\b" for marker in BIRTH_DATE_MARKERS]
    return any(re.search(pattern, source) for pattern in patterns)


def _touches_health_table(endpoint, *, seen: set[str] | None = None) -> bool:
    """Whether the handler reaches a health table, following helpers.

    A handler typically delegates its query to a module-level function, so
    matching only the handler body missed the whole shape. This walks the call
    graph within the endpoint's own module, which covers how the API is actually
    written, and still follows one hop into imported helpers when their source
    is available.

    ``seen`` is the visited set: without it a self-referencing helper would
    recurse forever during boot.

    REMAINING LIMIT: a table name built at runtime, or a query reached through a
    different package's internals, is still not detected. This is a backstop,
    not a proof; review remains required.
    """
    import inspect

    if endpoint is None:
        return False
    seen = set() if seen is None else seen
    module_name = getattr(endpoint, "__module__", "")
    seen.add(f"{module_name}.{getattr(endpoint, '__qualname__', endpoint)}")

    try:
        source = inspect.getsource(endpoint)
    except (OSError, TypeError):
        return False

    if _source_names_health_table(source):
        return True

    module = inspect.getmodule(endpoint)

    for name in _called_names(source):
        if name in {"execute", "fetchone", "fetchall", "commit"} or name in GATE_NAMES:
            continue
        helper = _resolve_helper(endpoint, module, name)
        if helper is None:
            continue
        key = f"{getattr(helper, '__module__', '')}.{getattr(helper, '__qualname__', name)}"
        if key in seen:
            continue
        seen.add(key)
        if _touches_health_table(helper, seen=seen):
            return True
    return False


def assert_health_routes(app, *, min_detected: int | None = None) -> None:
    """Fail at boot if any route touching health data lacks a gate.

    Detection is automatic (see ``_touches_health_table``) with an explicit,
    justified exemption list, so a newly added health route cannot ship ungated
    just because nobody remembered to add it here.

    ``min_detected`` defaults to the production floor; small probe apps in tests
    lower it, but the shipped app is always checked against the real minimum.
    """
    from app.main import _iter_api_routes  # single walker, one place

    floor = MIN_DETECTED_HEALTH_ROUTES if min_detected is None else min_detected

    ungated: list[str] = []
    detected = 0
    for path, route, router_deps in _iter_api_routes(app):
        methods = (getattr(route, "methods", set()) or set()) - {"HEAD", "OPTIONS"}
        if not methods:
            continue
        if not _touches_health_table(getattr(route, "endpoint", None)):
            continue
        detected += 1
        names = _route_dependency_names(getattr(route, "dependant", None))
        names |= {getattr(d, "__name__", str(d)) for d in router_deps}
        for method in sorted(methods):
            key = f"{method} {path}"
            if key in GATE_EXEMPT:
                continue
            if not (GATE_NAMES & names):
                ungated.append(key)

    # A guard that inspects nothing always passes, which is worse than no guard:
    # it looks like protection. Detection is text-based, so a refactor could make
    # it blind; that must be a loud boot failure, not a silent green.
    if detected < floor:
        raise RuntimeError(
            f"Pemeriksaan gerbang vakum: hanya {detected} route kesehatan terdeteksi "
            f"(minimal {floor}). Deteksi kemungkinan rusak."
        )

    if ungated:
        raise RuntimeError(f"Route data kesehatan tanpa gerbang: {sorted(set(ungated))}")


__all__ = ["age_gate", "health_data_gate", "assert_health_routes", "uuid"]
