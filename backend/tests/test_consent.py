"""T-011: separate consent (FR-001, PDP-001..PDP-004), TC-001.

The controlling case is TC-001 (PRD I8): refusing consent must leave no health
data stored. Every health table is checked, not a sample, because "nothing was
stored" is a universal claim and a sampled check would hide exactly the bug
this test exists to catch.
"""

from __future__ import annotations

import time
import uuid

import jwt
import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app

SECRET = b"consent-test-secret-0123456789abcdef"
KID = "test"
NOW = int(time.time())

# Every table holding user health data (PRD I3).
HEALTH_TABLES = ("screenings", "clearances", "profiles", "injuries", "body_metrics")


def _client(database_url: str | None):
    settings = Settings(
        auth_keys={KID: SECRET},
        auth_algorithms=["HS256"],
        database_url=database_url,
        enable_diagnostics=True,
    )
    return TestClient(create_app(settings=settings), raise_server_exceptions=False)


def _token(user_id: uuid.UUID) -> str:
    return jwt.encode(
        {"sub": str(user_id), "iat": NOW, "exp": NOW + 3600},
        SECRET,
        algorithm="HS256",
        headers={"kid": KID},
    )


def _create_user(dsn: str, user_id: uuid.UUID) -> None:
    """Insert the users row that consents.user_id references."""
    import psycopg

    with psycopg.connect(dsn, autocommit=True) as conn:
        conn.execute("insert into users (id, birth_date) values (%s, %s)", (user_id, "2000-01-01"))


def _count(dsn: str, table: str, user_id: uuid.UUID) -> int:
    import psycopg

    with psycopg.connect(dsn, autocommit=True) as conn:
        if table == "clearances":
            row = conn.execute(
                "select count(*) from clearances c "
                "join screenings s on s.id = c.screening_id where s.user_id = %s",
                (user_id,),
            ).fetchone()
        else:
            row = conn.execute(
                f"select count(*) from {table} where user_id = %s", (user_id,)
            ).fetchone()
    return int(row[0])


def test_tc_001_rejecting_consent_stores_no_health_data(fresh_db):
    """TC-001: without health consent the gate is shut and nothing is stored."""
    user_id = uuid.uuid4()
    dsn = fresh_db.dsn
    _create_user(dsn, user_id)
    client = _client(dsn)
    auth = {"Authorization": f"Bearer {_token(user_id)}"}

    # Only research is granted; the two health purposes are left refused.
    granted = client.post(
        "/v1/consents",
        json={"purpose": "research", "doc_version": "2026-12-01"},
        headers=auth,
    )
    assert granted.status_code == 201, granted.text

    # FR-001: health questions stay closed.
    blocked = client.post("/v1/_screening_probe", json={}, headers=auth)
    assert blocked.status_code == 403, blocked.text
    assert blocked.json()["error"]["code"] == "STATUS_BLOCKED"

    for table in HEALTH_TABLES:
        assert _count(dsn, table, user_id) == 0, f"{table} menyimpan data kesehatan"


def test_gate_opens_only_when_both_health_purposes_active(fresh_db):
    """FR-001 is a gate, not a wall: with both consents it opens (and not before)."""
    user_id = uuid.uuid4()
    dsn = fresh_db.dsn
    _create_user(dsn, user_id)
    client = _client(dsn)
    auth = {"Authorization": f"Bearer {_token(user_id)}"}

    assert client.post("/v1/_screening_probe", json={}, headers=auth).status_code == 403

    # One of the two is not enough.
    r = client.post(
        "/v1/consents", json={"purpose": "service", "doc_version": "2026-12-01"}, headers=auth
    )
    assert r.status_code == 201, r.text
    assert client.post("/v1/_screening_probe", json={}, headers=auth).status_code == 403

    r = client.post(
        "/v1/consents", json={"purpose": "cross_border", "doc_version": "2026-12-01"}, headers=auth
    )
    assert r.status_code == 201, r.text
    ok = client.post("/v1/_screening_probe", json={}, headers=auth)
    assert ok.status_code == 200, ok.text


def test_purposes_are_separate_rows(fresh_db):
    """PDP-001: each purpose is asked and stored independently."""
    user_id = uuid.uuid4()
    dsn = fresh_db.dsn
    _create_user(dsn, user_id)
    client = _client(dsn)
    auth = {"Authorization": f"Bearer {_token(user_id)}"}

    for purpose in ("service", "research", "llm", "cross_border"):
        r = client.post(
            "/v1/consents", json={"purpose": purpose, "doc_version": "2026-12-01"}, headers=auth
        )
        assert r.status_code == 201, r.text

    import psycopg

    with psycopg.connect(dsn, autocommit=True) as conn:
        rows = conn.execute(
            "select id, purpose from consents where user_id = %s", (user_id,)
        ).fetchall()

    # Four independent rows, not one row that implies the others.
    assert len(rows) == 4
    assert {r[1] for r in rows} == {"service", "research", "llm", "cross_border"}


def test_research_and_llm_do_not_gate_core_function(fresh_db):
    """PDP-002: refusing research/LLM must not reduce core functionality."""
    user_id = uuid.uuid4()
    dsn = fresh_db.dsn
    _create_user(dsn, user_id)
    client = _client(dsn)
    auth = {"Authorization": f"Bearer {_token(user_id)}"}

    for purpose in ("service", "cross_border"):
        r = client.post(
            "/v1/consents", json={"purpose": purpose, "doc_version": "2026-12-01"}, headers=auth
        )
        assert r.status_code == 201, r.text

    # research and llm were never granted, yet the core gate is open.
    assert client.post("/v1/_screening_probe", json={}, headers=auth).status_code == 200


@pytest.mark.parametrize(
    "body, field",
    [
        ({"purpose": "marketing", "doc_version": "2026-12-01"}, "purpose"),
        ({"purpose": "service", "doc_version": "   "}, "doc_version"),
        ({"purpose": "service"}, "doc_version"),
    ],
)
def test_invalid_consent_body_is_400_invalid_field(fresh_db, body, field):
    """PRD I7 allows 400 INVALID_FIELD only; FastAPI's 422 means NO_FEASIBLE_PLAN."""
    user_id = uuid.uuid4()
    dsn = fresh_db.dsn
    _create_user(dsn, user_id)
    client = _client(dsn)

    r = client.post(
        "/v1/consents", json=body, headers={"Authorization": f"Bearer {_token(user_id)}"}
    )
    assert r.status_code == 400, r.text
    err = r.json()["error"]
    assert err["code"] == "INVALID_FIELD"
    assert err["field"] == field


def test_withdrawn_consent_closes_the_gate(fresh_db):
    """A consent that has been withdrawn must stop counting (PDP-004/PDP-013)."""
    user_id = uuid.uuid4()
    dsn = fresh_db.dsn
    _create_user(dsn, user_id)
    client = _client(dsn)
    auth = {"Authorization": f"Bearer {_token(user_id)}"}

    for purpose in ("service", "cross_border"):
        r = client.post(
            "/v1/consents", json={"purpose": purpose, "doc_version": "2026-12-01"}, headers=auth
        )
        assert r.status_code == 201, r.text
    assert client.post("/v1/_screening_probe", json={}, headers=auth).status_code == 200

    # Withdraw the cross_border consent directly; there is no API for it yet
    # (PRD I4 has no withdrawal endpoint -- tracked as debt for T-052), so the
    # gate is proven against the column it reads.
    import psycopg

    with psycopg.connect(dsn, autocommit=True) as conn:
        conn.execute(
            "update consents set withdrawn_at = now() "
            "where user_id = %s and purpose = %s",
            (user_id, "cross_border"),
        )

    blocked = client.post("/v1/_screening_probe", json={}, headers=auth)
    assert blocked.status_code == 403, blocked.text


def test_withdrawal_survives_a_later_regrant(fresh_db):
    """A withdrawn purpose must not be reopened by an older active row.

    The gate must consider the *latest* row per purpose. Granting
    cross_border, withdrawing it, granting service, then granting and
    withdrawing cross_border again must leave the gate shut, because the
    current state of cross_border is withdrawn.
    """
    user_id = uuid.uuid4()
    dsn = fresh_db.dsn
    _create_user(dsn, user_id)
    client = _client(dsn)
    auth = {"Authorization": f"Bearer {_token(user_id)}"}

    import psycopg

    def grant(purpose, doc="v1"):
        with psycopg.connect(dsn, autocommit=True) as conn:
            conn.execute(
                "insert into consents (id, user_id, purpose, doc_version, granted_at) "
                "values (gen_random_uuid(), %s, %s, %s, now())",
                (user_id, purpose, doc),
            )

    def withdraw(purpose):
        with psycopg.connect(dsn, autocommit=True) as conn:
            conn.execute(
                "update consents set withdrawn_at = now() "
                "where user_id = %s and purpose = %s and withdrawn_at is null",
                (user_id, purpose),
            )

    # Cycle 1: cross_border granted then withdrawn.
    grant("cross_border")
    withdraw("cross_border")
    # Service is granted and stays.
    grant("service")
    # Cycle 2: cross_border granted again, then withdrawn again.
    grant("cross_border")
    withdraw("cross_border")

    blocked = client.post("/v1/_screening_probe", json={}, headers=auth)
    assert blocked.status_code == 403, (
        "gerbang terbuka padahal cross_border sudah dicabut dua kali: "
        f"{blocked.text}"
    )


def test_identity_comes_from_token_not_body(fresh_db):
    """NFR-014: a user_id in the request body must never decide the owner."""
    dsn = fresh_db.dsn
    owner, victim = uuid.uuid4(), uuid.uuid4()
    _create_user(dsn, owner)
    _create_user(dsn, victim)
    client = _client(dsn)

    r = client.post(
        "/v1/consents",
        # Attacker tries to write a consent for somebody else.
        json={"purpose": "service", "doc_version": "2026-12-01", "user_id": str(victim)},
        headers={"Authorization": f"Bearer {_token(owner)}"},
    )
    # The body field is rejected outright, not silently honoured.
    assert r.status_code == 400, r.text
    assert r.json()["error"]["code"] == "INVALID_FIELD"

    import psycopg

    with psycopg.connect(dsn, autocommit=True) as conn:
        total = conn.execute("select count(*) from consents").fetchone()[0]
    assert total == 0, "permintaan yang ditolak tetap menulis baris"


def test_can_not_see_other_users_consents(fresh_db):
    """NFR-008 holds through the API, not only at the SQL layer."""
    dsn = fresh_db.dsn
    alice, bob = uuid.uuid4(), uuid.uuid4()
    _create_user(dsn, alice)
    _create_user(dsn, bob)
    client = _client(dsn)

    r = client.post(
        "/v1/consents",
        json={"purpose": "service", "doc_version": "2026-12-01"},
        headers={"Authorization": f"Bearer {_token(alice)}"},
    )
    assert r.status_code == 201, r.text

    seen = client.get("/v1/consents", headers={"Authorization": f"Bearer {_token(bob)}"})
    assert seen.status_code == 200, seen.text
    assert seen.json()["consents"] == []


def test_consent_routes_require_a_token(fresh_db):
    client = _client(fresh_db.dsn)
    assert client.get("/v1/consents").status_code == 401
    r = client.post("/v1/consents", json={"purpose": "service", "doc_version": "2026-12-01"})
    assert r.status_code == 401


def test_doc_version_and_granted_at_are_recorded(fresh_db):
    """PDP-004: the document version and the time of each consent are evidence."""
    user_id = uuid.uuid4()
    dsn = fresh_db.dsn
    _create_user(dsn, user_id)
    client = _client(dsn)
    auth = {"Authorization": f"Bearer {_token(user_id)}"}

    before = int(time.time())
    r = client.post(
        "/v1/consents", json={"purpose": "service", "doc_version": "2026-12-01"}, headers=auth
    )
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["doc_version"] == "2026-12-01"
    assert body["withdrawn_at"] is None

    import psycopg

    with psycopg.connect(dsn, autocommit=True) as conn:
        row = conn.execute(
            "select doc_version, extract(epoch from granted_at), withdrawn_at "
            "from consents where id = %s",
            (body["id"],),
        ).fetchone()
    assert row[0] == "2026-12-01"
    assert abs(float(row[1]) - before) <= 60, "waktu persetujuan bukan waktu saat ini"
    assert row[2] is None


def test_two_document_versions_are_kept(fresh_db):
    """PDP-004: an older grant stays auditable after the notice is versioned up."""
    user_id = uuid.uuid4()
    dsn = fresh_db.dsn
    _create_user(dsn, user_id)
    client = _client(dsn)
    auth = {"Authorization": f"Bearer {_token(user_id)}"}

    for version in ("2026-01-01", "2026-12-01"):
        r = client.post(
            "/v1/consents", json={"purpose": "service", "doc_version": version}, headers=auth
        )
        assert r.status_code == 201, r.text

    import psycopg

    with psycopg.connect(dsn, autocommit=True) as conn:
        versions = [
            r[0]
            for r in conn.execute(
                "select doc_version from consents where user_id = %s order by granted_at",
                (user_id,),
            ).fetchall()
        ]
    assert versions == ["2026-01-01", "2026-12-01"]


def test_privacy_notice_covers_pdp_003_fields():
    """PDP-003 names seven items the privacy notice must contain."""
    from app.privacy.notice import PRIVACY_NOTICE, PRIVACY_NOTICE_VERSION

    assert PRIVACY_NOTICE_VERSION == "2026-12-01"
    required = (
        "legal_basis",
        "purposes",
        "data_kinds",
        "retention",
        "collected_items",
        "processing_period",
        "user_rights",
    )
    for key in required:
        assert PRIVACY_NOTICE.get(key), f"{key} kosong atau tidak ada"
