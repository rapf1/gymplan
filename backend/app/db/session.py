"""Database access for request handling.

Implements the I3a contract from T-003: every transaction runs as the
non-login ``app_user`` role and carries the caller's identity in
``app.user_id``. The identity comes from a verified JWT ``sub`` (NFR-014) and
is set with ``SET LOCAL`` (``set_config(..., is_local=true)``) so it dies at
COMMIT/ROLLBACK and can never leak into the next request that borrows the same
pooled connection.

Driver note: this module imports ``psycopg``, which is currently a *dev*
dependency (``optional-dependencies.dev``) because `psycopg`/`psycopg-binary`
are LGPL-3.0-only -- a temporary, explicitly-flagged exception pending legal
review (PRD Lampiran 5). Before the API is deployed, psycopg must move to the
runtime dependency set once that review closes.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from contextlib import contextmanager

import psycopg


@contextmanager
def user_transaction(dsn: str, user_id: uuid.UUID) -> Iterator[psycopg.Connection]:
    """Open a transaction bound to ``user_id`` as ``app_user``.

    The caller owns the commit/rollback boundary.
    """
    if not dsn:
        raise RuntimeError("DATABASE_URL belum dikonfigurasi")
    with psycopg.connect(dsn, autocommit=False) as conn:
        conn.execute("set local role app_user")
        conn.execute("select set_config('app.user_id', %s, true)", (str(user_id),))
        yield conn
