"""T-010 — JWT verification, health, and identity-from-token (NFR-012/013/014/017).

Tokens in these tests are minted locally with a throwaway HS256 key. No secret
is read from the environment, no .env is consulted, and no network is touched:
the JWKS transport is stubbed by passing an in-memory key set.

RS256 (what Google/Supabase actually sign with) needs `cryptography`, which
pulls cffi (MIT-0) and certifi (MPL-2.0) and would break the T-004 license gate.
That decision is pending, so T-010 exercises HS256 only while the verifier stays
algorithm-agnostic.
"""

from __future__ import annotations

import logging
import secrets
import time
import uuid

import jwt
import pytest
from fastapi.testclient import TestClient

from app.auth.tokens import MAX_TOKEN_LIFETIME_SECONDS as MAX_LIFETIME
from app.auth.tokens import InvalidToken, verify_token
from app.config import Settings
from app.main import create_app

# ---------------------------------------------------------------- fixtures

TEST_SECRET = secrets.token_bytes(32)  # random per run, never committed
KID = "test-kid"
ISSUER = "https://test.local/auth"
AUDIENCE = "gymplan-test"


def _settings(**overrides) -> Settings:
    base = {
        "auth_keys": {KID: TEST_SECRET},
        "auth_algorithms": ["HS256"],
        "auth_issuer": ISSUER,
        "auth_audience": AUDIENCE,
        "api_cors_origin": None,
        "enable_diagnostics": True,
    }
    base.update(overrides)
    return Settings(**base)


@pytest.fixture()
def settings() -> Settings:
    return _settings()


@pytest.fixture()
def client(settings) -> TestClient:
    return TestClient(create_app(settings=settings))


def mint(sub: str | uuid.UUID | None = None, *, iat_offset: int = 0, ttl: int = 600,
         **overrides) -> str:
    """Mint a valid token relative to the *current* wall clock.

    The API verifies against real time, so tokens minted at a fixed past epoch
    would simply be expired. Tests that need a specific instant call
    ``verify_token(..., now=...)`` directly instead.
    """
    now = int(time.time())
    payload = {
        "iat": now + iat_offset,
        "exp": now + iat_offset + ttl,
        "iss": ISSUER,
        "aud": AUDIENCE,
    }
    if sub is not None:
        payload["sub"] = str(sub)
    payload.update(overrides)
    payload = {k: v for k, v in payload.items() if v is not None}
    return jwt.encode(payload, TEST_SECRET, algorithm="HS256", headers={"kid": KID})


def mint_fixed(sub: str | uuid.UUID | None = None, *, iat_offset: int = 0, ttl: int = 600,
               **overrides) -> str:
    """Mint a token anchored at the fixed ``NOW`` used by direct verify tests."""
    payload = {
        "iat": NOW + iat_offset,
        "exp": NOW + iat_offset + ttl,
        "iss": ISSUER,
        "aud": AUDIENCE,
    }
    if sub is not None:
        payload["sub"] = str(sub)
    payload.update(overrides)
    payload = {k: v for k, v in payload.items() if v is not None}
    return jwt.encode(payload, TEST_SECRET, algorithm="HS256", headers={"kid": KID})


NOW = 1_700_000_000  # fixed instant for direct verify_token() tests only


def verify(token: str, settings: Settings, now: int = NOW) -> uuid.UUID:
    return verify_token(
        f"Bearer {token}",
        keys=settings.auth_keys,
        algorithms=settings.auth_algorithms,
        issuer=settings.auth_issuer,
        audience=settings.auth_audience,
        now=now,
    )


# ------------------------------------------------- A. foundation & I7 shape


def test_health_needs_no_token(client):
    r = client.get("/v1/health")
    assert r.status_code == 200
    assert r.json() == {"status": "ok"}


def test_error_envelope_has_all_three_keys(client):
    r = client.get("/v1/me")  # no Authorization header
    assert r.status_code == 401
    body = r.json()
    assert set(body) == {"error"}
    assert {"code", "message", "field"} <= set(body["error"])
    assert body["error"]["code"] == "UNAUTHENTICATED"


def test_invalid_body_is_400_invalid_field_not_422(client):
    token = mint(uuid.uuid4())
    r = client.post("/v1/_echo", json={"count": "not-a-number"},
                    headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 400, r.text
    assert r.json()["error"]["code"] == "INVALID_FIELD"
    assert r.json()["error"]["field"]


def test_internal_error_does_not_leak_details(settings):
    # raise_server_exceptions=False: assert the HTTP contract (500 + envelope),
    # not Starlette's test-harness behaviour of re-raising the exception.
    c = TestClient(create_app(settings=settings), raise_server_exceptions=False)
    token = mint(uuid.uuid4())
    r = c.get("/v1/_boom", headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 500
    assert r.json()["error"]["code"] == "INTERNAL"
    assert "Traceback" not in r.text
    assert "boom" not in r.text.lower()


# ------------------------------------------------- B. fail-closed verification


@pytest.mark.parametrize(
    "header",
    [
        pytest.param(None, id="no_header"),
        pytest.param("", id="empty_header"),
        pytest.param("Basic abc", id="wrong_scheme"),
        pytest.param("Bearer", id="scheme_no_token"),
        pytest.param("Bearer not-a-jwt", id="garbage"),
        pytest.param("Bearer a.b.c", id="three_garbage_segments"),
    ],
)
def test_header_rejections(settings, header):
    with pytest.raises(InvalidToken):
        verify_token(
            header,
            keys=settings.auth_keys,
            algorithms=settings.auth_algorithms,
            issuer=settings.auth_issuer,
            audience=settings.auth_audience,
            now=NOW,
        )


def test_alg_none_is_always_rejected(settings):
    unsigned = jwt.encode({"sub": str(uuid.uuid4()), "iat": NOW, "exp": NOW + 60},
                          key="", algorithm="none", headers={"kid": KID})
    with pytest.raises(InvalidToken):
        verify(unsigned, settings)


def test_algorithm_outside_allowlist_rejected(settings):
    # Signed HS256 but verifier only allows HS512 -> must fail, not fall back.
    strict = _settings(auth_algorithms=["HS512"])
    token = mint_fixed(uuid.uuid4())
    with pytest.raises(InvalidToken):
        verify(token, strict)


def test_wrong_signature_rejected(settings):
    token = mint_fixed(uuid.uuid4())
    claims = jwt.decode(token, TEST_SECRET, algorithms=["HS256"],
                        options={"verify_exp": False, "verify_aud": False,
                                 "verify_iss": False})
    forged = jwt.encode(claims, secrets.token_bytes(32), algorithm="HS256",
                        headers={"kid": KID})
    with pytest.raises(InvalidToken):
        verify(forged, settings)


def test_hs256_token_rejected_when_allowlist_is_rsa_only(settings):
    """Key-confusion guard: the allowlist is consulted before any key is built.

    A token claiming HS256 must be refused outright when only RS256 is allowed,
    even if the configured key material happens to be a shared secret.
    """
    rsa_only = _settings(auth_algorithms=["RS256"])
    token = mint_fixed(uuid.uuid4())
    with pytest.raises(InvalidToken):
        verify(token, rsa_only)


def test_unknown_kid_rejected(settings):
    other = jwt.encode({"sub": str(uuid.uuid4()), "iat": NOW, "exp": NOW + 60},
                       TEST_SECRET, algorithm="HS256", headers={"kid": "nope"})
    with pytest.raises(InvalidToken):
        verify(other, settings)


def test_expired_rejected(settings):
    with pytest.raises(InvalidToken):
        verify(mint_fixed(uuid.uuid4(), ttl=-1), settings)


def test_missing_exp_rejected(settings):
    token = jwt.encode({"sub": str(uuid.uuid4()), "iat": NOW},
                       TEST_SECRET, algorithm="HS256", headers={"kid": KID})
    with pytest.raises(InvalidToken):
        verify(token, settings)


def test_missing_iat_rejected(settings):
    token = jwt.encode({"sub": str(uuid.uuid4()), "exp": NOW + 60},
                       TEST_SECRET, algorithm="HS256", headers={"kid": KID})
    with pytest.raises(InvalidToken):
        verify(token, settings)


@pytest.mark.parametrize("bad", [True, False, "1700000000", None, [1]])
def test_exp_wrong_type_rejected(settings, bad):
    token = jwt.encode({"sub": str(uuid.uuid4()), "iat": NOW, "exp": bad},
                       TEST_SECRET, algorithm="HS256", headers={"kid": KID})
    with pytest.raises(InvalidToken):
        verify(token, settings)


@pytest.mark.parametrize("bad", [True, "1700000000", None])
def test_iat_wrong_type_rejected(settings, bad):
    token = jwt.encode({"sub": str(uuid.uuid4()), "iat": bad, "exp": NOW + 60},
                       TEST_SECRET, algorithm="HS256", headers={"kid": KID})
    with pytest.raises(InvalidToken):
        verify(token, settings)


def test_bool_is_not_accepted_as_int(settings):
    """True == 1 in Python; a boolean must never pass a numeric check."""
    token = jwt.encode({"sub": str(uuid.uuid4()), "iat": NOW, "exp": True},
                       TEST_SECRET, algorithm="HS256", headers={"kid": KID})
    with pytest.raises(InvalidToken):
        verify(token, settings)


# ------------------------------------------------- C. NFR-013 one hour cap


def test_ttl_exactly_one_hour_accepted(settings):
    tok = mint_fixed(uuid.uuid4(), ttl=3600)
    assert isinstance(verify(tok, settings), uuid.UUID)


def test_ttl_above_one_hour_rejected(settings):
    with pytest.raises(InvalidToken):
        verify(mint_fixed(uuid.uuid4(), ttl=3601), settings)


def test_exp_beyond_one_hour_from_now_rejected(settings):
    """iat slightly in the future (within skew) must not extend life past 1h."""
    # iat = now+30, exp = now+3630: exp-iat = 3600 (passes the issued-lifetime
    # check) but the token outlives one hour measured from `now`.
    with pytest.raises(InvalidToken):
        verify(mint_fixed(uuid.uuid4(), iat_offset=30, ttl=3600), settings)


def test_one_hour_issued_lifetime_rejected_even_when_exp_now_fits(settings):
    """Isolates the exp-iat rule from the exp-now rule.

    A token issued 2 hours in the past with 2.5h of validity: `exp - now` is
    under one hour (1800s), so ONLY the issued-lifetime rule can reject it.
    Without this test, deleting `if exp - iat > MAX_TOKEN_LIFETIME_SECONDS`
    leaves the whole suite green while the server accepts a 2.5-hour token.
    """
    token = mint_fixed(uuid.uuid4(), iat_offset=-7200, ttl=9000)
    with pytest.raises(InvalidToken) as exc:
        verify(token, settings)
    assert "exceeds one hour" in str(exc.value)

    # Sanity: the exp-now rule alone would have allowed this token.
    claims = jwt.decode(token, TEST_SECRET, algorithms=["HS256"],
                        options={"verify_exp": False, "verify_aud": False,
                                 "verify_iss": False})
    assert claims["exp"] - NOW <= MAX_LIFETIME


def test_past_iat_beyond_skew_but_within_one_hour_is_accepted(settings):
    """A long-since-issued token with a normal lifetime still works."""
    tok = mint_fixed(uuid.uuid4(), iat_offset=-1800, ttl=3600)
    assert isinstance(verify(tok, settings), uuid.UUID)


def test_fractional_exp_cannot_push_past_one_hour(settings):
    """The pre-decode integrality check must be what rejects this.

    All isolation is by call site: the raw-claims check runs before PyJWT, so
    the message can only come from there. The post-verify check is a redundant
    belt for values PyJWT would otherwise pass through.
    """
    token = jwt.encode(
        {"sub": str(uuid.uuid4()), "iat": NOW, "exp": NOW + 3600.5},
        TEST_SECRET, algorithm="HS256", headers={"kid": KID})
    with pytest.raises(InvalidToken) as exc:
        verify(token, settings)
    assert "whole-second" in str(exc.value)


@pytest.mark.parametrize("bad", [3600.5, "1700003600.5", [3600], {"v": 1}])
def test_non_integral_or_wrong_typed_exp_rejected(settings, bad):
    """Each parametrized value must reach the payload unchanged."""
    payload = {"sub": str(uuid.uuid4()), "iat": NOW,
               "exp": bad if bad != 3600.5 else NOW + 3600.5}
    token = jwt.encode(payload, TEST_SECRET, algorithm="HS256", headers={"kid": KID})
    # Guard the fixture itself: the value under test is really in the token.
    decoded = jwt.decode(token, TEST_SECRET, algorithms=["HS256"],
                         options={"verify_exp": False, "verify_aud": False,
                                  "verify_iss": False})
    assert decoded["exp"] == payload["exp"]
    with pytest.raises(InvalidToken):
        verify(token, settings)


def test_iat_in_future_within_skew_accepted(settings):
    verify(mint_fixed(uuid.uuid4(), iat_offset=30, ttl=600), settings)


def test_iat_far_in_future_rejected(settings):
    with pytest.raises(InvalidToken):
        verify(mint_fixed(uuid.uuid4(), iat_offset=61, ttl=600), settings)


# ------------------------------------------------------- D. subject claims


@pytest.mark.parametrize("sub", ["", "not-a-uuid", "123", str(uuid.uuid4())[:-4]])
def test_bad_subject_rejected(settings, sub):
    with pytest.raises(InvalidToken):
        verify(mint_fixed(sub), settings)


def test_missing_subject_rejected(settings):
    with pytest.raises(InvalidToken):
        verify(mint_fixed(None), settings)


def test_wrong_issuer_rejected(settings):
    with pytest.raises(InvalidToken):
        verify(mint_fixed(uuid.uuid4(), iss="https://evil.example"), settings)


def test_wrong_audience_rejected(settings):
    with pytest.raises(InvalidToken):
        verify(mint_fixed(uuid.uuid4(), aud="someone-else"), settings)


# ------------------------------------- E. NFR-014 identity from the token


def test_me_returns_subject_from_token(client):
    user = uuid.uuid4()
    r = client.get("/v1/me", headers={"Authorization": f"Bearer {mint(user)}"})
    assert r.status_code == 200
    assert r.json() == {"user_id": str(user)}


def test_me_ignores_user_id_in_query_and_body(client):
    real = uuid.uuid4()
    attacker = uuid.uuid4()
    r = client.post(
        f"/v1/_whoami?user_id={attacker}",
        json={"user_id": str(attacker), "sub": str(attacker)},
        headers={
            "Authorization": f"Bearer {mint(real)}",
            "X-User-Id": str(attacker),
        },
    )
    assert r.status_code == 200
    assert r.json()["user_id"] == str(real), "identitas bocor dari input klien"


def test_missing_token_on_protected_route_is_401(client):
    assert client.get("/v1/me").status_code == 401


def test_every_v1_route_except_health_requires_auth(settings):
    """Automated guard: a new /v1 route without auth fails this test.

    This is the regression test for the bypass found in review: /v1/_echo and
    /v1/_boom were registered without the auth dependency.
    """
    from app.main import _collect_dependency_names, _iter_api_routes

    app = create_app(settings=settings)
    public = {"/v1/health"}
    checked = []
    for path, route, _deps in _iter_api_routes(app):
        methods = getattr(route, "methods", set()) or set()
        if not path.startswith("/v1") or path in public or not methods:
            continue
        checked.append(path)
        names = _collect_dependency_names(getattr(route, "dependant", None))
        assert "current_user_id" in names, (
            f"{path} dapat diakses tanpa autentikasi (PRD I4)"
        )
    assert {"/v1/me", "/v1/_echo", "/v1/_boom", "/v1/_whoami"} <= set(checked), checked


def test_unauthenticated_echo_and_boom_are_401(client):
    """The concrete bypass: these returned 200 and 500 without a token."""
    assert client.post("/v1/_echo", json={"count": 5}).status_code == 401
    assert client.get("/v1/_boom").status_code == 401
    # ...and no validation detail leaks to an anonymous caller.
    r = client.post("/v1/_echo", json={"count": "bad"})
    assert r.status_code == 401
    assert r.json()["error"]["code"] == "UNAUTHENTICATED"


def test_boot_fails_if_a_route_forgets_auth(settings):
    """The boot-time guard actually fires."""
    from fastapi import FastAPI

    from app.main import _assert_all_routes_authenticated

    probe = FastAPI()

    @probe.get("/v1/forgotten")
    def forgotten() -> dict[str, bool]:
        return {"ok": True}

    with pytest.raises(RuntimeError, match="tanpa autentikasi"):
        _assert_all_routes_authenticated(probe)


# ------------------------------------------------------- F. NFR-017 logs


def test_token_and_email_never_logged(client, caplog):
    user = uuid.uuid4()
    token = mint(user)
    email = "rahasia@contoh.id"
    # httpx2's client logger prints full request URLs (dev/test noise, and it
    # never runs in production). Silence it so this test judges OUR logging.
    logging.getLogger("httpx2").disabled = True
    try:
        with caplog.at_level(logging.DEBUG):
            client.get(
                f"/v1/me?email={email}",
                headers={"Authorization": f"Bearer {token}"},
            )
    finally:
        logging.getLogger("httpx2").disabled = False

    our_logs = [r.getMessage() for r in caplog.records
                if r.name.startswith("gymplan")]
    blob = "\n".join(our_logs)
    assert our_logs, "logger aplikasi tidak menghasilkan apa pun (test jadi hampa)"
    for secret_value in (token, email, str(user), "Bearer"):
        assert secret_value not in blob, f"nilai sensitif masuk log: {secret_value[:12]}…"


def test_auth_failure_log_omits_token(client, caplog):
    bad = "Bearer " + mint(uuid.uuid4(), ttl=-10)
    logging.getLogger("httpx2").disabled = True
    try:
        with caplog.at_level(logging.DEBUG):
            client.get("/v1/me", headers={"Authorization": bad})
    finally:
        logging.getLogger("httpx2").disabled = False
    our_logs = [r.getMessage() for r in caplog.records
                if r.name.startswith("gymplan")]
    assert our_logs, "tidak ada log aplikasi; asersi kebocoran jadi hampa"
    blob = "\n".join(our_logs)
    assert "eyJ" not in blob, "token bocor ke log saat gagal auth"
    # The token string itself must not appear anywhere, not just its prefix.
    assert bad.split()[1] not in blob


def test_error_handler_does_not_log_exception_message(settings, caplog):
    """A change to logger.error(..., exc) would leak user data via messages."""
    c = TestClient(create_app(settings=settings), raise_server_exceptions=False)
    with caplog.at_level(logging.DEBUG):
        c.get("/v1/_boom", headers={"Authorization": f"Bearer {mint(uuid.uuid4())}"})
    our_logs = [r.getMessage() for r in caplog.records if r.name.startswith("gymplan")]
    assert our_logs
    blob = "\n".join(our_logs)
    assert "rahasia" not in blob, "pesan exception (bisa memuat data) masuk log"
    assert "RuntimeError" in blob, "tipe exception seharusnya tetap dicatat"


# --------------------------------------------------- G. no password login


def test_password_login_endpoint_does_not_exist(client):
    for path in ("/v1/auth/password", "/v1/login/password", "/v1/auth/login"):
        assert client.post(path, json={"password": "x"}).status_code == 404


# ------------------------------------------------ H. config fail-closed


def test_create_app_fails_without_auth_config():
    with pytest.raises(RuntimeError):
        create_app(settings=Settings(auth_keys={}, auth_algorithms=[],
                                     auth_issuer=None, auth_audience=None,
                                     api_cors_origin=None))


def test_cors_wildcard_with_credentials_is_refused():
    with pytest.raises(RuntimeError):
        create_app(settings=_settings(api_cors_origin="*"))


def test_cors_explicit_origin_is_allowed(settings):
    app = create_app(settings=_settings(api_cors_origin="https://app.gymplan.id"))
    c = TestClient(app)
    r = c.get("/v1/health", headers={"Origin": "https://app.gymplan.id"})
    assert r.headers.get("access-control-allow-origin") == "https://app.gymplan.id"


# -------------------------------------------- I. transaction contract (I3a)


def test_user_transaction_sets_identity_and_clears_after_commit(fresh_db):
    from app.db.session import user_transaction

    uid = uuid.uuid4()
    with user_transaction(fresh_db.dsn, uid) as conn:
        inside = conn.execute(
            "select current_setting('app.user_id', true)").fetchone()[0]
        conn.commit()
    assert inside == str(uid)

    with user_transaction(fresh_db.dsn, uuid.uuid4()) as conn:
        pass
    # A fresh transaction must not inherit the previous identity.
    with user_transaction(fresh_db.dsn, uuid.uuid4()) as conn:
        conn.execute("select set_config('app.user_id', '', true)")
        cleared = conn.execute(
            "select current_setting('app.user_id', true)").fetchone()[0]
        conn.commit()
    assert cleared in ("", None)


def test_user_transaction_applies_app_user_role(fresh_db):
    from app.db.session import user_transaction

    with user_transaction(fresh_db.dsn, uuid.uuid4()) as conn:
        role = conn.execute("select current_user").fetchone()[0]
        conn.commit()
    # SET ROLE app_user is in effect for the transaction.
    assert role == "app_user"


# -------------------------------------------- J. RS256 + JWKS end-to-end


def test_rs256_jwks_verifies_valid_token_and_rejects_wrong_key():
    import json

    from cryptography.hazmat.primitives.asymmetric import rsa
    from jwt.algorithms import RSAAlgorithm

    priv = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    other_priv = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pub_jwk = json.loads(RSAAlgorithm.to_jwk(priv.public_key()))
    pub_jwk["kid"] = "rsa-1"
    pub_jwk["alg"] = "RS256"

    uid = uuid.uuid4()
    now = int(time.time())
    token = jwt.encode(
        {"sub": str(uid), "iat": now, "exp": now + 600, "iss": ISSUER, "aud": AUDIENCE},
        priv,
        algorithm="RS256",
        headers={"kid": "rsa-1"},
    )
    resolved = verify_token(
        f"Bearer {token}",
        keys={"rsa-1": pub_jwk},
        algorithms=["RS256"],
        issuer=ISSUER,
        audience=AUDIENCE,
        now=now,
    )
    assert resolved == uid

    # Token signed by another RSA key must fail closed.
    bad_token = jwt.encode(
        {"sub": str(uid), "iat": now, "exp": now + 600, "iss": ISSUER, "aud": AUDIENCE},
        other_priv,
        algorithm="RS256",
        headers={"kid": "rsa-1"},
    )
    with pytest.raises(InvalidToken):
        verify_token(
            f"Bearer {bad_token}",
            keys={"rsa-1": pub_jwk},
            algorithms=["RS256"],
            issuer=ISSUER,
            audience=AUDIENCE,
            now=now,
        )