"""Fixtures for the database tests (T-003, NFR-008).

A throwaway PostgreSQL cluster is created per test session under the Hermes
scratch dir. We deliberately do NOT touch the system cluster: on this machine
the OS user has no role there and ``sudo`` needs a password.

Cleanup guarantee (required): teardown runs in a ``finally`` block, so the
cluster is stopped and its data directory removed even when a test raises.
"""

from __future__ import annotations

import os
import socket
import subprocess
import time
from collections.abc import Iterator
from pathlib import Path

import pytest

SCRATCH = Path(
    os.environ.get("HERMES_SCRATCH_DIR")
    or Path.home() / ".hermes" / "cache" / "scratch" / "gymplan-pg"
)

DATABASE = "gymplan_test"
SUPERUSER = "postgres"


def _bin(name: str) -> str:
    """Locate a PostgreSQL binary, failing loudly instead of skipping."""
    from shutil import which

    found = which(name)
    if found is None:
        raise RuntimeError(
            f"PostgreSQL binary '{name}' not found on PATH. T-003 requires a real "
            "PostgreSQL (initdb/pg_ctl/psql). Refusing to skip: a silently skipped "
            "RLS test would hide a NFR-008 regression."
        )
    return found


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


class Cluster:
    """A private, throwaway PostgreSQL cluster owned by the current OS user."""

    def __init__(self, root: Path) -> None:
        self.root = root
        self.data = root / "data"
        self.sock = root / "sock"
        self.log = root / "postgres.log"
        self.port = _free_port()
        self.started = False

    @property
    def dsn(self) -> str:
        return (
            f"host=127.0.0.1 port={self.port} user={SUPERUSER} "
            f"dbname={DATABASE}"
        )

    def admin_dsn(self) -> str:
        return f"host=127.0.0.1 port={self.port} user={SUPERUSER} dbname=postgres"

    def start(self) -> None:
        self.root.mkdir(parents=True, exist_ok=True)
        self.sock.mkdir(parents=True, exist_ok=True)
        subprocess.run(
            [_bin("initdb"), "-D", str(self.data), "-U", SUPERUSER,
             "--auth=trust", "--no-sync", "--encoding=UTF8", "--locale=C"],
            check=True, capture_output=True, text=True,
        )
        subprocess.run(
            [_bin("pg_ctl"), "-D", str(self.data), "-l", str(self.log),
             "-o", f"-p {self.port} -k {self.sock} -c listen_addresses=127.0.0.1",
             "-w", "-t", "30", "start"],
            check=True, capture_output=True, text=True,
        )
        self.started = True

    def create_database(self) -> None:
        import psycopg

        with psycopg.connect(self.admin_dsn(), autocommit=True) as conn:
            conn.execute(f'create database "{DATABASE}"')

    def stop(self) -> None:
        if not self.started:
            return
        subprocess.run(
            [_bin("pg_ctl"), "-D", str(self.data), "-m", "immediate", "-w", "-t", "30", "stop"],
            check=False, capture_output=True, text=True,
        )
        self.started = False


@pytest.fixture(scope="session")
def pg_cluster() -> Iterator[Cluster]:
    import shutil

    root = SCRATCH / f"run-{os.getpid()}-{int(time.time())}"
    cluster = Cluster(root)
    try:
        cluster.start()
        cluster.create_database()
        yield cluster
    finally:
        # Always shut the server down AND remove the data directory, even if a
        # test above us raised. A leaked cluster would hold a port and disk.
        cluster.stop()
        shutil.rmtree(root, ignore_errors=True)


@pytest.fixture()
def fresh_db(pg_cluster: Cluster) -> Iterator[Cluster]:
    """Migrated-from-scratch database, rolled back and dropped afterwards."""
    from db import migrate

    migrate.migrate(pg_cluster.dsn, migrations_dir=Path(__file__).parents[1] / "db" / "migrations")
    try:
        yield pg_cluster
    finally:
        migrate.drop_all(pg_cluster.dsn)
