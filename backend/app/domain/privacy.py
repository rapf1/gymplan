"""Privacy lifecycle helpers (PDP-005..PDP-007)."""

from __future__ import annotations


def replay_deletions(conn) -> int:
    """PDP-007: reapply tombstone deletions after restoring a backup.

    Run as the database admin/service role BEFORE reopening the application
    after any backup restore. Only user IDs exist in the tombstone table — zero
    health data is ever retained there.
    """
    cur = conn.execute(
        "delete from users u "
        "using deleted_account_tombstones t "
        "where u.id = t.user_id"
    )
    return cur.rowcount
