"""Versioned migration runner for GymPlan (PRD I9).

Every migration is a numbered ``NNNN_name.sql`` file with a matching
``NNNN_name.rollback.sql``. This module applies them in order, records what it
applied in ``schema_migrations``, and can roll them back in reverse order.
"""

from __future__ import annotations

import re
from pathlib import Path

import psycopg

DEFAULT_MIGRATIONS = Path(__file__).resolve().parent / "migrations"
_NAME = re.compile(r"^(\d{4})_([a-z0-9_]+)\.sql$")


def _pairs(migrations_dir: Path) -> list[tuple[str, Path, Path]]:
    """Return (version, up_sql, down_sql) sorted by version."""
    found: dict[str, tuple[Path, Path | None]] = {}
    for path in migrations_dir.glob("*.sql"):
        if path.name.endswith(".rollback.sql"):
            continue
        match = _NAME.match(path.name)
        if not match:
            continue
        version = match.group(1)
        down = path.with_name(f"{version}_{match.group(2)}.rollback.sql")
        found[version] = (path, down if down.exists() else None)

    missing = [
        version for version, (_up, down) in found.items() if down is None
    ]
    if missing:
        raise RuntimeError(
            f"Migration tanpa skrip mundur (PRD I9): {', '.join(sorted(missing))}"
        )
    return [(v, found[v][0], found[v][1]) for v in sorted(found)]


def _ensure_bookkeeping(conn: psycopg.Connection) -> None:
    conn.execute(
        "create table if not exists schema_migrations ("
        " version text primary key,"
        " applied_at timestamptz not null default now())"
    )


def migrate(dsn: str, migrations_dir: Path = DEFAULT_MIGRATIONS) -> list[str]:
    """Apply every not-yet-applied migration. Idempotent."""
    applied: list[str] = []
    with psycopg.connect(dsn, autocommit=True) as conn:
        _ensure_bookkeeping(conn)
        done = {
            row[0] for row in conn.execute("select version from schema_migrations")
        }
        for version, up, _down in _pairs(migrations_dir):
            if version in done:
                continue
            conn.execute(up.read_text(encoding="utf-8"))
            conn.execute(
                "insert into schema_migrations (version) values (%s)", (version,)
            )
            applied.append(version)
    return applied


def rollback(dsn: str, migrations_dir: Path = DEFAULT_MIGRATIONS) -> list[str]:
    """Undo applied migrations, newest first, using their rollback scripts."""
    rolled: list[str] = []
    with psycopg.connect(dsn, autocommit=True) as conn:
        _ensure_bookkeeping(conn)
        done = {
            row[0] for row in conn.execute("select version from schema_migrations")
        }
        for version, _up, down in reversed(_pairs(migrations_dir)):
            if version not in done:
                continue
            conn.execute(down.read_text(encoding="utf-8"))
            conn.execute(
                "delete from schema_migrations where version = %s", (version,)
            )
            rolled.append(version)
    return rolled


def drop_all(dsn: str) -> None:
    """Test helper: remove the public schema contents created by migrations."""
    with psycopg.connect(dsn, autocommit=True) as conn:
        conn.execute("drop schema public cascade")
        conn.execute("create schema public")
