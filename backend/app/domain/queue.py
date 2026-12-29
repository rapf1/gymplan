"""Session queue (FR-114).

A missed session is not dropped: it stays at the head of the queue so it comes
back on the next training day, which is what keeps a broken week from turning
into a broken plan.
"""

from __future__ import annotations


def next_session(queue: list[str], completed: list[str]) -> str:
    """The first session in the cycle that has not been completed this cycle.

    ``completed`` lists what the user actually did, in any order. When every
    session in the cycle is done, the queue restarts from the beginning.
    """
    if not queue:
        raise ValueError("antrean sesi kosong")
    done = set(completed)
    for template in queue:
        if template not in done:
            return template
    return queue[0]
