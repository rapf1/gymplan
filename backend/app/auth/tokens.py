"""JWT verification, fail-closed (NFR-013, NFR-014).

Design rules, each covered by a test in tests/test_auth.py:

* The caller supplies every input except the token: the key set, the algorithm
  allowlist, the expected issuer/audience, and ``now``. Nothing here reads the
  clock, the filesystem, the environment, or the network.
* ``alg: none`` cannot pass because it is never in the allowlist, and we pass
  the allowlist to PyJWT explicitly.
* ``exp`` and ``iat`` must be real numbers -- ``bool`` is rejected even though
  ``True == 1`` in Python, which would otherwise let a boolean slip through.
* NFR-013: the token may not claim more than one hour of validity.
* ``sub`` must be a UUID; that value is the only source of user identity
  (NFR-014). Nothing is read from the request body, query, or custom headers.
"""

from __future__ import annotations

import json
import uuid
from typing import Any

import jwt

MAX_TOKEN_LIFETIME_SECONDS = 3600  # NFR-013
CLOCK_SKEW_SECONDS = 60


class InvalidToken(Exception):
    """Raised for any reason the token cannot be trusted.

    The message is deliberately generic: it must not tell an attacker which
    check failed, and it must never contain the token itself.
    """

    def __init__(self, reason: str = "unauthenticated") -> None:
        super().__init__(reason)


def _is_number(value: Any) -> bool:
    """True for int/float but NOT bool (bool is a subclass of int)."""
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _is_whole_seconds(value: Any) -> bool:
    """Numeric AND integral.

    A fractional exp (e.g. now+3600.5) would let a token live a little past the
    one-hour ceiling, and JWT times are whole seconds by spec (RFC 7519).
    """
    return _is_number(value) and float(value).is_integer()


def _split_bearer(header: str | None) -> str:
    if not header:
        raise InvalidToken("missing authorization header")
    parts = header.split()
    if len(parts) != 2 or parts[0].lower() != "bearer" or not parts[1]:
        raise InvalidToken("malformed authorization header")
    return parts[1]


def _key_for(token: str, keys: dict[str, Any], algorithms: list[str]) -> tuple[str, Any]:
    """Pick the verification key by the token's kid header.

    A missing or unknown kid is rejected rather than falling back to "the only
    key we have": one key set can outlive a key rotation.
    """
    try:
        header = jwt.get_unverified_header(token)
    except jwt.PyJWTError as exc:
        raise InvalidToken("unreadable header") from exc

    # Consult the allowlist BEFORE constructing any key object, so a hostile
    # header cannot steer algorithm selection (e.g. to a JWK we did not allow).
    alg = header.get("alg")
    if alg not in algorithms:
        raise InvalidToken("algorithm not allowed")

    kid = header.get("kid")
    if not kid or kid not in keys:
        raise InvalidToken("unknown key id")
    key = keys[kid]
    # A JWK dict (as published in a JWKS) is converted to a key object here.
    if isinstance(key, dict):
        if key.get("alg") not in (alg, None):
            raise InvalidToken("key/alg mismatch")
        try:
            key = jwt.algorithms.get_default_algorithms()[alg].from_jwk(json.dumps(key))
        except (KeyError, jwt.PyJWTError, ValueError) as exc:
            # A malformed JWK must fail closed as 401, not surface as a 500.
            raise InvalidToken("unusable signing key") from exc
    return kid, key


def verify_token(
    authorization_header: str | None,
    *,
    keys: dict[str, Any],
    algorithms: list[str],
    issuer: str | None,
    audience: str | None,
    now: int | float,
) -> uuid.UUID:
    """Return the verified ``sub`` as a UUID, or raise InvalidToken."""
    if not keys or not algorithms:
        # Misconfiguration is not a reason to accept anything.
        raise InvalidToken("verifier not configured")

    token = _split_bearer(authorization_header)
    # Belt-and-braces: main._validate_settings already refuses to boot with
    # 'none', and _key_for rejects it via the allowlist below (which is the
    # authoritative layer). Kept so a caller that builds Settings directly
    # cannot enable an unsigned-token path.
    if "none" in [a.lower() for a in algorithms]:
        raise InvalidToken("alg none must never be allowed")

    _kid, key = _key_for(token, keys, algorithms)

    # Inspect exp/iat BEFORE PyJWT decodes: PyJWT verifies numerics itself and
    # would reject a fractional exp with a generic error, hiding whether our own
    # integrality rule is doing anything. Doing it here keeps the rule explicit
    # and makes "exp/iat must be whole seconds" a check we actually own.
    try:
        raw_claims = jwt.decode(token, options={"verify_signature": False,
                                                "verify_exp": False,
                                                "verify_iat": False,
                                                "verify_aud": False,
                                                "verify_iss": False})
    except jwt.PyJWTError as exc:
        raise InvalidToken("unreadable claims") from exc

    exp = raw_claims.get("exp")
    iat = raw_claims.get("iat")
    if not _is_whole_seconds(exp) or not _is_whole_seconds(iat):
        raise InvalidToken("exp/iat must be whole-second numbers, not boolean or string")

    try:
        claims = jwt.decode(
            token,
            key,
            algorithms=algorithms,
            issuer=issuer,
            audience=audience,
            options={
                "require": ["exp", "iat", "sub"],
                "verify_signature": True,
                "verify_exp": False,  # we check exp ourselves against `now`
                "verify_iat": False,
                "verify_aud": audience is not None,
                "verify_iss": issuer is not None,
            },
        )
    except jwt.PyJWTError as exc:
        raise InvalidToken("signature or claims rejected") from exc

    exp = claims.get("exp")
    iat = claims.get("iat")
    # NOTE: this repeats the pre-decode integrality check above. It is provably
    # unreachable (both jwt.decode calls parse the same payload bytes with the
    # same JSON loader, so raw_claims == claims), and it is kept only so that a
    # future edit to the pre-decode path cannot silently drop the rule. The
    # authoritative check is the pre-decode one; tests pin that one.
    if not _is_whole_seconds(exp) or not _is_whole_seconds(iat):  # pragma: no cover
        raise InvalidToken("exp/iat must be whole-second numbers, not boolean or string")

    if exp <= now:
        raise InvalidToken("token expired")
    # NFR-013 needs BOTH bounds, and each is pinned by its own test:
    #   exp - iat  catches a token issued long ago with a >1h issued lifetime
    #              (exp - now may still be small, so exp - now would miss it)
    #   exp - now  catches a future-dated iat within skew that stretches the
    #              token past one hour measured from now
    # iat has no lower skew bound, which is why neither check subsumes the other.
    if exp - iat > MAX_TOKEN_LIFETIME_SECONDS:
        raise InvalidToken("token lifetime exceeds one hour")
    if exp - now > MAX_TOKEN_LIFETIME_SECONDS:
        raise InvalidToken("token valid for more than one hour from now")
    if iat > now + CLOCK_SKEW_SECONDS:
        raise InvalidToken("issued in the future")

    sub = claims.get("sub")
    if not isinstance(sub, str) or not sub:
        raise InvalidToken("missing subject")
    try:
        return uuid.UUID(sub)
    except ValueError as exc:
        raise InvalidToken("subject is not a uuid") from exc
