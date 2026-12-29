"""T-012: age check that stores nothing when refused (SAFE-001).

Covers the TASKS.md criterion: age 18 and 61 are refused and the database stays
empty. PRD B: the valid range is 19-60 inclusive.
"""

from __future__ import annotations

import datetime as dt
import time
import uuid

import jwt
import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app

SECRET = b"age-test-secret-0123456789abcdef012"
KID = "test"
NOW = int(time.time())

# Pin "today" so the 19/60 boundaries do not drift with the machine clock.
PINNED_TODAY = dt.date(2026, 12, 29)


@pytest.fixture(autouse=True)
def _pin_clock(monkeypatch):
    from app.api import age as age_module

    monkeypatch.setattr(age_module, "today_utc", lambda: PINNED_TODAY)

TABLES = ("users", "consents", "screenings", "profiles", "injuries", "body_metrics")


def _client(dsn):
    return TestClient(
        create_app(settings=Settings(auth_keys={KID: SECRET}, auth_algorithms=["HS256"],
                                     database_url=dsn)),
        raise_server_exceptions=False,
    )


def _token(user_id: uuid.UUID) -> str:
    return jwt.encode({"sub": str(user_id), "iat": NOW, "exp": NOW + 3600}, SECRET,
                      algorithm="HS256", headers={"kid": KID})


def _rows(dsn) -> dict[str, int]:
    import psycopg

    with psycopg.connect(dsn, autocommit=True) as conn:
        return {t: conn.execute(f"select count(*) from {t}").fetchone()[0] for t in TABLES}


def _age_check(client, user_id, birth_date):
    return client.post(
        "/v1/age-check",
        json={"birth_date": birth_date},
        headers={"Authorization": f"Bearer {_token(user_id)}"},
    )


@pytest.mark.parametrize("birth_date", ["2008-06-01", "1965-06-01"])
def test_under_19_and_over_60_are_refused_and_store_nothing(fresh_db, birth_date):
    """SAFE-001: refuse without storing the data.

    Anchored to the pinned clock (2026-12-29): 2008-06-01 is 18 with a birthday
    still ahead, 1965-06-01 is 61.
    """
    user_id = uuid.uuid4()
    client = _client(fresh_db.dsn)

    r = _age_check(client, user_id, birth_date)

    assert r.status_code == 200, r.text
    assert r.json()["eligible"] is False
    assert _rows(fresh_db.dsn) == dict.fromkeys(TABLES, 0), "data tersimpan padahal usia ditolak"


def test_age_19_and_60_are_accepted(fresh_db):
    """SAFE-001 boundary: both ends of the range are inside it.

    With today pinned to 2026-12-29: 2008-12-29 is exactly 18 -> refused,
    2007-12-29 is exactly 19 -> accepted, 1966-12-29 is exactly 60 -> accepted.
    """
    for birth_date in ("2007-12-29", "1966-12-29"):
        user_id = uuid.uuid4()
        client = _client(fresh_db.dsn)
        r = _age_check(client, user_id, birth_date)
        assert r.status_code == 200, r.text
        assert r.json()["eligible"] is True

    import psycopg

    with psycopg.connect(fresh_db.dsn, autocommit=True) as conn:
        assert conn.execute("select count(*) from users").fetchone()[0] == 2


def test_birthday_not_yet_reached_is_not_counted(fresh_db):
    """SAFE-001: age is whole years, so a pending birthday does not count yet.

    Someone born 2008-12-30 is still 17 on 2026-12-29 and must be refused; the
    day after, they turn 18 -- still refused, but for a different year count.
    Born 2007-12-30 they are 18 today and 19 tomorrow, so the year rollover is
    what decides, not just the year difference.
    """
    client = _client(fresh_db.dsn)

    # 18 with the birthday tomorrow -> refused.
    r = _age_check(client, uuid.uuid4(), "2008-12-30")
    assert r.status_code == 200
    assert r.json()["eligible"] is False

    # Exactly 19 today -> accepted.
    r = _age_check(client, uuid.uuid4(), "2007-12-29")
    assert r.json()["eligible"] is True

    # 18 today, turning 19 tomorrow -> refused (year diff alone would accept).
    r = _age_check(client, uuid.uuid4(), "2007-12-30")
    assert r.json()["eligible"] is False


def test_ut_09_boundary_ages_are_inclusive():
    """UT-09: 19 and 60 are accepted; 18 and 61 are refused.

    Explicit both-sides assertion, because the upper bound previously had no
    test that could fail: a 61-year-old born 1965 also failed the lower bound,
    so removing `<= 60` left the suite green.
    """
    from app.domain.age import is_eligible

    today = dt.date(2026, 12, 29)
    assert is_eligible(dt.date(2007, 12, 29), today) is True   # exactly 19
    assert is_eligible(dt.date(2008, 12, 29), today) is False   # exactly 18
    assert is_eligible(dt.date(1966, 12, 29), today) is True    # exactly 60
    assert is_eligible(dt.date(1965, 12, 28), today) is False   # 61 years + 1 day
    # A 61-year-old far from the lower bound: isolates the upper bound alone.
    assert is_eligible(dt.date(1950, 1, 1), today) is False


def test_age_check_accepts_60_and_refuses_61(fresh_db):
    """SAFE-001 over the API: the store-nothing rule holds for the upper bound too."""
    client = _client(fresh_db.dsn)

    refused = _age_check(client, uuid.uuid4(), "1965-12-28")
    assert refused.status_code == 200
    assert refused.json()["eligible"] is False, "usia 61 harus ditolak"
    # SAFE-001: the refused user's data is not stored at all.
    assert _rows(fresh_db.dsn) == dict.fromkeys(TABLES, 0)

    accepted = _age_check(client, uuid.uuid4(), "1966-12-29")
    assert accepted.status_code == 200
    assert accepted.json()["eligible"] is True


def test_invalid_birth_date_is_400_invalid_field(fresh_db):
    client = _client(fresh_db.dsn)
    for bad in ("not-a-date", "2030-01-01", ""):
        r = _age_check(client, uuid.uuid4(), bad)
        assert r.status_code == 400, f"{bad!r} -> {r.text}"
        assert r.json()["error"]["code"] == "INVALID_FIELD"
        assert r.json()["error"]["field"] == "birth_date"


def test_age_check_requires_a_token(fresh_db):
    client = _client(fresh_db.dsn)
    assert client.post("/v1/age-check", json={"birth_date": "2000-01-01"}).status_code == 401
